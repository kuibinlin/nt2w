"""WI-008 C3, C4 and C5: a worker runs a job under its lease, beats while it works, and retries a bounded number of times."""

import asyncio
import uuid

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.core.settings import JobSettings
from n2watch.jobs.service import Lease, claim_job, reclaim_expired_leases
from n2watch.jobs.tables import JobStatus
from n2watch.jobs.worker import run_job
from tests.integration.jobs.harness import (
    age_lease,
    enqueue_noop_job,
    load_job,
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

    async def __call__(self, lease: Lease) -> None:
        self.started.set()
        try:
            await self.may_finish.wait()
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
    sessions: Sessions, job_settings: JobSettings, stream: str
) -> None:
    attempts_seen: list[int] = []

    async def always_fails(lease: Lease) -> None:
        attempts_seen.append(lease.attempt)
        raise ConnectionError("the far end went away")

    job_id = await enqueue_noop_job(sessions)
    async with running_worker(job_settings, sessions, stream, always_fails):
        job = await wait_for_status(
            sessions, job_id, JobStatus.FAILED, dispatch=(job_settings, stream)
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
