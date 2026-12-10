"""A worker runs a job under its lease, beats while it works, and retries a bounded number of times
(WI-008 C3 to C5); it saves a result with the job's completion and gives the job back when stopped (WI-014)."""

import asyncio
import uuid

from psycopg.errors import DeadlockDetected
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.core.settings import JobSettings
from nt2w.jobs.broker import RUN_JOB_TASK, create_broker
from nt2w.jobs.service import JobPostponed, Lease, claim_job, reclaim_expired_leases
from nt2w.jobs.tables import JobStage, JobStatus, ProcessingJob
from nt2w.jobs.worker import SaveResult, StageWorker, register_job_task, run_job
from tests.integration.jobs.harness import (
    age_lease,
    age_publication,
    enqueue_noop_job,
    load_job,
    load_outbox_event,
    make_due,
    running_worker,
    wait_for_status,
    wait_until,
)

Sessions = async_sessionmaker[AsyncSession]


class BlockingWork:
    """Work that runs until the test lets it finish, and records how it ended."""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.may_finish = asyncio.Event()
        self.was_cancelled = False

    async def __call__(self, lease: Lease) -> SaveResult | None:
        self.started.set()
        try:
            await self.may_finish.wait()
            return None
        except asyncio.CancelledError:
            self.was_cancelled = True
            raise


async def test_c3_work_is_cancelled_and_nothing_written_when_another_worker_takes_the_job(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    work = BlockingWork()
    first_worker = asyncio.create_task(run_job(sessions, job_settings, job_id, work))
    await work.started.wait()

    await age_lease(sessions, job_id)
    async with sessions.begin() as session:
        await reclaim_expired_leases(session, job_settings)
    await make_due(sessions, job_id)
    async with sessions.begin() as session:
        second_lease = await claim_job(session, job_id, job_settings)
    assert second_lease is not None

    # The first worker's next heartbeat finds the job gone and stops its work.
    await asyncio.wait_for(first_worker, timeout=10)

    assert work.was_cancelled
    job = await load_job(sessions, job_id)
    # Only the reclaim wrote to the job; the stale worker wrote nothing.
    assert (job.status, job.fencing_token, job.last_error) == (
        JobStatus.RUNNING,
        2,
        "lease expired",
    )


async def test_c4_the_heartbeat_extends_the_lease_while_the_work_runs(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    work = BlockingWork()
    worker = asyncio.create_task(run_job(sessions, job_settings, job_id, work))
    await work.started.wait()
    claimed = await load_job(sessions, job_id)
    assert claimed.lease_expires_at is not None

    async def lease_was_extended() -> bool:
        job = await load_job(sessions, job_id)
        assert job.lease_expires_at is not None and claimed.lease_expires_at is not None
        return job.lease_expires_at > claimed.lease_expires_at

    await wait_until(lease_was_extended)
    work.may_finish.set()
    await asyncio.wait_for(worker, timeout=10)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts, job.lease_expires_at) == (JobStatus.SUCCEEDED, 1, None)


async def test_c5_a_job_whose_work_always_fails_ends_failed_after_the_last_attempt(
    sessions: Sessions, job_settings: JobSettings, stream: str, stream_prefix: str
) -> None:
    attempts_seen: list[int] = []

    async def always_fails(lease: Lease) -> None:
        attempts_seen.append(lease.attempt)
        raise ConnectionError("the far end went away")

    job_id = await enqueue_noop_job(sessions)
    async with running_worker(job_settings, sessions, stream, always_fails):
        job = await wait_for_status(
            sessions, job_id, JobStatus.FAILED, dispatch=(job_settings, stream_prefix)
        )

    assert attempts_seen == [1, 2, 3]
    assert job.attempts == job_settings.job_max_attempts == 3
    assert job.last_error == "ConnectionError: the far end went away"


async def test_a_message_for_a_job_that_does_not_exist_is_ignored(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    ran = False

    async def must_not_run(lease: Lease) -> None:
        nonlocal ran
        ran = True

    await run_job(sessions, job_settings, uuid.uuid4(), must_not_run)

    assert not ran


async def test_wi014_c3_a_result_is_saved_in_the_transaction_that_completes_the_job(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    status_seen_while_saving: list[str] = []

    async def save(session: AsyncSession) -> None:
        # The job's row is already locked and marked succeeded in this same transaction.
        status = await session.scalar(
            select(ProcessingJob.status).where(ProcessingJob.id == job_id)
        )
        assert status is not None
        status_seen_while_saving.append(status)

    async def work(lease: Lease) -> SaveResult:
        return save

    job_id = await enqueue_noop_job(sessions)
    await run_job(sessions, job_settings, job_id, work)

    assert status_seen_while_saving == [JobStatus.SUCCEEDED]
    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED


async def test_wi014_c3_a_result_that_cannot_be_saved_fails_the_attempt_and_nothing_is_kept(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    async def save(session: AsyncSession) -> None:
        raise LookupError("no such video")

    async def work(lease: Lease) -> SaveResult:
        return save

    job_id = await enqueue_noop_job(sessions)
    await run_job(sessions, job_settings, job_id, work)

    job = await load_job(sessions, job_id)
    # The completion was rolled back with the failed save.
    assert (job.status, job.attempts, job.finished_at) == (JobStatus.RETRY_WAIT, 1, None)
    assert job.last_error == "LookupError: no such video"


async def test_wi017_a_save_ended_by_a_deadlock_is_tried_again_without_redoing_the_work(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    """A finished transcription is not thrown away for a passing database error."""
    saves: list[int] = []
    works: list[int] = []

    async def save(session: AsyncSession) -> None:
        saves.append(1)
        if len(saves) == 1:
            raise OperationalError("UPDATE videos ...", {}, DeadlockDetected("deadlock detected"))

    async def work(lease: Lease) -> SaveResult:
        works.append(1)
        return save

    job_id = await enqueue_noop_job(sessions)
    await run_job(sessions, job_settings, job_id, work)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.SUCCEEDED, 1)
    assert (len(works), len(saves)) == (1, 2)


async def test_a_save_that_keeps_failing_is_given_up_after_one_lease_term(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    """Saving is tried while the lease may hold, never forever."""
    # A lease of three seconds, shorter than an operator may set, keeps the test short.
    short_lease = job_settings.model_copy(update={"job_lease_seconds": 3})
    saves: list[int] = []

    async def save(session: AsyncSession) -> None:
        saves.append(1)
        raise OperationalError("UPDATE videos ...", {}, DeadlockDetected("deadlock detected"))

    async def work(lease: Lease) -> SaveResult:
        return save

    job_id = await enqueue_noop_job(sessions)
    await asyncio.wait_for(run_job(sessions, short_lease, job_id, work), timeout=10)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.RETRY_WAIT, 1)
    assert job.last_error is not None and job.last_error.startswith("OperationalError")
    assert len(saves) > 1


async def test_wi014_c3_a_worker_that_lost_its_job_saves_nothing(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    saved = False

    async def save(session: AsyncSession) -> None:
        nonlocal saved
        saved = True

    async def work(lease: Lease) -> SaveResult:
        # Another worker takes the job while this one is still working.
        await age_lease(sessions, lease.job_id)
        async with sessions.begin() as session:
            await reclaim_expired_leases(session, job_settings)
        return save

    job_id = await enqueue_noop_job(sessions)
    await run_job(sessions, job_settings, job_id, work)

    assert not saved
    assert (await load_job(sessions, job_id)).status == JobStatus.RETRY_WAIT


async def test_wi014_ac31_a_stopping_worker_gives_its_job_back_without_using_an_attempt(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    work = BlockingWork()
    stop = asyncio.Event()
    worker = asyncio.create_task(run_job(sessions, job_settings, job_id, work, stop))
    await work.started.wait()

    stop.set()
    await asyncio.wait_for(worker, timeout=10)

    assert work.was_cancelled
    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts, job.last_error) == (JobStatus.QUEUED, 0, None)


async def test_wi014_ac31_a_stopping_worker_claims_no_new_job(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    await age_publication(sessions, job_id)  # its message was sent: the one this call handles
    work = BlockingWork()
    stop = asyncio.Event()
    stop.set()

    await run_job(sessions, job_settings, job_id, work, stop)

    assert not work.started.is_set()
    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts, job.fencing_token) == (JobStatus.QUEUED, 0, 0)
    # The outbox event is rearmed: this message is acknowledged on return, and a new one
    # reaches another worker at once.
    assert (await load_outbox_event(sessions, job_id)).published_at is None


async def test_wi014_c4_a_job_from_the_stream_holds_a_slot_of_the_process_until_it_ends(
    sessions: Sessions, job_settings: JobSettings, stream: str
) -> None:
    broker = create_broker(job_settings, stream)
    work = BlockingWork()
    jobs = register_job_task(broker, sessions, job_settings, StageWorker(JobStage.NOOP, work))
    task = broker.find_task(RUN_JOB_TASK)
    assert task is not None
    job_id = await enqueue_noop_job(sessions)

    running = asyncio.create_task(task.original_func(str(job_id)))
    await work.started.wait()
    # Shutdown waits for the job, whichever receiver started it.
    await jobs.wait_until_idle(timeout_seconds=0.1)
    assert not running.done()

    work.may_finish.set()
    await jobs.wait_until_idle(timeout_seconds=10)
    assert running.done()
    await broker.shutdown()


async def test_wi017_c4_work_that_postpones_its_job_uses_no_attempt(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)

    async def not_yet(lease: Lease) -> SaveResult | None:
        raise JobPostponed("the stream is live")

    await run_job(sessions, job_settings, job_id, not_yet)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.RETRY_WAIT, 0)
    assert job.last_error == "JobPostponed: the stream is live"
