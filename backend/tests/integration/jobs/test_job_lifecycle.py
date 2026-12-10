"""A job's life in PostgreSQL: WI-008 C1 to C5, WI-014's release and permanent failure,
WI-017's postponement, WI-022's wait asked for by a platform, and WI-026's error class.

These tests call the service functions directly, with real PostgreSQL; the
tests in test_queue_gate.py run the same rules through Redis and Taskiq.
"""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.core.settings import JobSettings
from nt2w.jobs.service import (
    JobPostponed,
    Lease,
    LeaseLost,
    PermanentJobError,
    RetryAfter,
    claim_job,
    complete_job,
    enqueue_job,
    extend_lease,
    fail_job,
    postpone_job,
    rearm_unanswered_events,
    reclaim_expired_leases,
    release_job,
)
from nt2w.jobs.tables import JobStage, JobStatus, OutboxEvent, ProcessingJob
from tests.integration.jobs.harness import (
    age_lease,
    age_publication,
    enqueue_noop_job,
    load_job,
    load_outbox_event,
    make_due,
)

Sessions = async_sessionmaker[AsyncSession]


async def _claim(sessions: Sessions, job_id: uuid.UUID, settings: JobSettings) -> Lease | None:
    async with sessions.begin() as session:
        return await claim_job(session, job_id, settings)


async def _claim_or_fail(sessions: Sessions, job_id: uuid.UUID, settings: JobSettings) -> Lease:
    lease = await _claim(sessions, job_id, settings)
    assert lease is not None
    return lease


async def _count(sessions: Sessions, table: type[ProcessingJob] | type[OutboxEvent]) -> int:
    async with sessions() as session:
        count: int = await session.scalar(select(func.count()).select_from(table)) or 0
        return count


async def _reclaim(sessions: Sessions, settings: JobSettings) -> int:
    async with sessions.begin() as session:
        return await reclaim_expired_leases(session, settings)


async def test_c1_enqueue_writes_the_job_and_its_outbox_event_in_the_callers_transaction(
    sessions: Sessions,
) -> None:
    async with sessions() as session:
        await enqueue_job(session, JobStage.NOOP, "noop:rolled-back")
        await session.rollback()

    assert await _count(sessions, ProcessingJob) == 0
    assert await _count(sessions, OutboxEvent) == 0

    job_id = await enqueue_noop_job(sessions)

    job = await load_job(sessions, job_id)
    event = await load_outbox_event(sessions, job_id)
    assert (job.status, job.attempts, job.fencing_token) == (JobStatus.QUEUED, 0, 0)
    assert event.published_at is None


async def test_c1_a_key_with_an_active_job_is_not_enqueued_again(sessions: Sessions) -> None:
    async with sessions.begin() as session:
        first = await enqueue_job(session, JobStage.NOOP, "noop:same")
        second_in_same_transaction = await enqueue_job(session, JobStage.NOOP, "noop:same")
    async with sessions.begin() as session:
        in_a_later_transaction = await enqueue_job(session, JobStage.NOOP, "noop:same")

    assert first is not None
    assert second_in_same_transaction is None
    assert in_a_later_transaction is None
    assert await _count(sessions, ProcessingJob) == 1
    assert await _count(sessions, OutboxEvent) == 1


async def test_c1_concurrent_enqueues_of_one_key_make_one_job(sessions: Sessions) -> None:
    async def enqueue() -> uuid.UUID | None:
        async with sessions.begin() as session:
            return await enqueue_job(session, JobStage.NOOP, "noop:raced")

    results = await asyncio.gather(*(enqueue() for _ in range(5)))

    assert sum(result is not None for result in results) == 1
    assert await _count(sessions, ProcessingJob) == 1


async def test_c1_a_finished_key_can_be_enqueued_again(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions, "noop:again")
    lease = await _claim_or_fail(sessions, job_id, job_settings)
    async with sessions.begin() as session:
        await complete_job(session, lease)

    async with sessions.begin() as session:
        again = await enqueue_job(session, JobStage.NOOP, "noop:again")

    assert again is not None and again != job_id


async def test_c2_two_workers_claiming_one_job_at_once_get_one_lease(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)

    leases = await asyncio.gather(*(_claim(sessions, job_id, job_settings) for _ in range(5)))

    claimed = [lease for lease in leases if lease is not None]
    assert len(claimed) == 1
    assert (claimed[0].fencing_token, claimed[0].attempt) == (1, 1)
    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.RUNNING, 1)
    assert job.lease_expires_at is not None and job.heartbeat_at is not None


async def test_c2_a_running_finished_or_unknown_job_cannot_be_claimed(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    lease = await _claim_or_fail(sessions, job_id, job_settings)

    assert await _claim(sessions, job_id, job_settings) is None  # running

    async with sessions.begin() as session:
        await complete_job(session, lease)

    assert await _claim(sessions, job_id, job_settings) is None  # succeeded
    assert await _claim(sessions, uuid.uuid4(), job_settings) is None  # unknown
    assert (await load_job(sessions, job_id)).attempts == 1


async def test_c2_a_job_waiting_for_its_retry_cannot_be_claimed_early(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    lease = await _claim_or_fail(sessions, job_id, job_settings)
    async with sessions.begin() as session:
        await fail_job(session, lease, RuntimeError("try again"), job_settings)

    assert await _claim(sessions, job_id, job_settings) is None

    await make_due(sessions, job_id)
    assert await _claim(sessions, job_id, job_settings) is not None


async def test_c3_a_stale_worker_cannot_write_after_its_job_was_reclaimed_and_claimed_again(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    stale = await _claim_or_fail(sessions, job_id, job_settings)
    await age_lease(sessions, job_id)
    assert await _reclaim(sessions, job_settings) == 1
    await make_due(sessions, job_id)
    current = await _claim_or_fail(sessions, job_id, job_settings)

    assert current.fencing_token == stale.fencing_token + 1
    async with sessions.begin() as session:
        assert await extend_lease(session, stale, job_settings) is False
    with pytest.raises(LeaseLost):
        async with sessions.begin() as session:
            await complete_job(session, stale)
    with pytest.raises(LeaseLost):
        async with sessions.begin() as session:
            await fail_job(session, stale, RuntimeError("late"), job_settings)

    job = await load_job(sessions, job_id)
    assert (job.status, job.fencing_token, job.attempts) == (JobStatus.RUNNING, 2, 2)

    async with sessions.begin() as session:
        await complete_job(session, current)
    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED


async def test_c3_a_worker_whose_job_was_reclaimed_but_not_yet_claimed_cannot_write(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    stale = await _claim_or_fail(sessions, job_id, job_settings)
    await age_lease(sessions, job_id)
    await _reclaim(sessions, job_settings)

    with pytest.raises(LeaseLost):
        async with sessions.begin() as session:
            await complete_job(session, stale)
    assert (await load_job(sessions, job_id)).status == JobStatus.RETRY_WAIT


async def test_c3_a_live_lease_is_not_reclaimed(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    await _claim_or_fail(sessions, job_id, job_settings)

    assert await _reclaim(sessions, job_settings) == 0
    assert (await load_job(sessions, job_id)).status == JobStatus.RUNNING


async def test_c4_a_heartbeat_moves_the_lease_expiry_forward(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    lease = await _claim_or_fail(sessions, job_id, job_settings)
    await age_lease(sessions, job_id)

    async with sessions.begin() as session:
        assert await extend_lease(session, lease, job_settings) is True

    async with sessions.begin() as session:
        assert await reclaim_expired_leases(session, job_settings) == 0
    job = await load_job(sessions, job_id)
    assert job.lease_expires_at is not None and job.heartbeat_at is not None
    assert job.lease_expires_at > job.heartbeat_at


async def test_c5_a_failed_attempt_waits_with_backoff_and_rearms_the_outbox_event(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    lease = await _claim_or_fail(sessions, job_id, job_settings)

    async with sessions.begin() as session:
        await fail_job(session, lease, RuntimeError("the network dropped"), job_settings)

    job = await load_job(sessions, job_id)
    event = await load_outbox_event(sessions, job_id)
    assert job.status == JobStatus.RETRY_WAIT
    assert job.last_error == "RuntimeError: the network dropped"
    assert job.lease_expires_at is None
    assert job.claimed_at is not None and job.available_at > job.claimed_at
    assert event.published_at is None
    assert event.available_at == job.available_at


async def test_c5_the_last_attempt_fails_the_job_for_good(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    for _ in range(job_settings.job_max_attempts):
        await make_due(sessions, job_id)
        lease = await _claim_or_fail(sessions, job_id, job_settings)
        async with sessions.begin() as session:
            await fail_job(session, lease, RuntimeError("always"), job_settings)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.FAILED, job_settings.job_max_attempts)
    assert job.finished_at is not None
    await make_due(sessions, job_id)
    assert await _claim(sessions, job_id, job_settings) is None


async def test_c5_an_expired_lease_counts_as_an_attempt_and_the_last_one_fails_the_job(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    for _ in range(job_settings.job_max_attempts):
        await make_due(sessions, job_id)
        await _claim_or_fail(sessions, job_id, job_settings)
        await age_lease(sessions, job_id)
        assert await _reclaim(sessions, job_settings) == 1

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.FAILED, job_settings.job_max_attempts)
    assert job.last_error == "lease expired"


async def test_an_event_long_unanswered_is_rearmed_only_while_its_job_waits(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    waiting = await enqueue_noop_job(sessions)
    running = await enqueue_noop_job(sessions)
    await _claim_or_fail(sessions, running, job_settings)
    for job_id in (waiting, running):
        await age_publication(sessions, job_id)

    async with sessions.begin() as session:
        rearmed = await rearm_unanswered_events(session, job_settings)

    assert rearmed == 1
    assert (await load_outbox_event(sessions, waiting)).published_at is None
    assert (await load_outbox_event(sessions, running)).published_at is not None


async def test_wi014_c5_a_permanent_failure_fails_the_job_at_once(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    lease = await _claim_or_fail(sessions, job_id, job_settings)

    async with sessions.begin() as session:
        await fail_job(session, lease, PermanentJobError("the aligner refused"), job_settings)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.FAILED, 1)
    assert job.last_error == "PermanentJobError: the aligner refused"
    assert job.finished_at is not None
    await make_due(sessions, job_id)
    assert await _claim(sessions, job_id, job_settings) is None


async def test_wi022_c3_a_job_told_to_wait_is_not_retried_sooner(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    lease = await _claim_or_fail(sessions, job_id, job_settings)

    async with sessions.begin() as session:
        await fail_job(session, lease, RetryAfter("Telegram is busy", 3600), job_settings)

    job = await load_job(sessions, job_id)
    event = await load_outbox_event(sessions, job_id)
    assert job.status == JobStatus.RETRY_WAIT
    assert job.last_error == "RetryAfter: Telegram is busy"
    # The backoff here is a second (job_settings); the platform asked for an hour.
    assert job.claimed_at is not None
    assert job.available_at >= job.claimed_at + timedelta(seconds=3600)
    assert event.available_at == job.available_at


async def test_wi022_c3_a_job_told_to_wait_on_its_last_attempt_fails_for_good(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    for _ in range(job_settings.job_max_attempts):
        lease = await _claim_or_fail(sessions, job_id, job_settings)
        async with sessions.begin() as session:
            await fail_job(session, lease, RetryAfter("busy", 1), job_settings)
        await make_due(sessions, job_id)

    assert (await load_job(sessions, job_id)).status == JobStatus.FAILED


async def test_wi014_ac31_a_released_job_is_queued_again_without_using_an_attempt(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    lease = await _claim_or_fail(sessions, job_id, job_settings)

    async with sessions.begin() as session:
        await release_job(session, lease)

    job = await load_job(sessions, job_id)
    event = await load_outbox_event(sessions, job_id)
    assert (job.status, job.attempts, job.lease_expires_at) == (JobStatus.QUEUED, 0, None)
    # Its message is sent again at once, so another worker takes it without waiting.
    assert event.published_at is None
    assert event.available_at <= job.available_at
    next_lease = await _claim_or_fail(sessions, job_id, job_settings)
    assert (next_lease.attempt, next_lease.fencing_token) == (1, 2)


async def test_wi014_c5_a_stale_worker_cannot_release_the_job(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    stale = await _claim_or_fail(sessions, job_id, job_settings)
    await age_lease(sessions, job_id)
    await _reclaim(sessions, job_settings)
    await make_due(sessions, job_id)
    await _claim_or_fail(sessions, job_id, job_settings)

    with pytest.raises(LeaseLost):
        async with sessions.begin() as session:
            await release_job(session, stale)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.RUNNING, 2)


async def test_wi017_a_job_names_its_video_and_its_lease_carries_it(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    video_id = uuid.uuid4()
    async with sessions.begin() as session:
        job_id = await enqueue_job(
            session, JobStage.SUMMARISE_VIDEO, f"summarise_video:{video_id}", video_id=video_id
        )
    assert job_id is not None

    lease = await _claim_or_fail(sessions, job_id, job_settings)

    assert lease.video_id == video_id
    assert (await load_job(sessions, job_id)).video_id == video_id


async def test_wi017_c4_a_postponed_job_waits_without_using_an_attempt(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    settings = job_settings.model_copy(update={"job_postpone_minutes": 60})
    job_id = await enqueue_noop_job(sessions)
    lease = await _claim_or_fail(sessions, job_id, settings)

    async with sessions.begin() as session:
        await postpone_job(session, lease, JobPostponed("the stream is live"), settings)
        database_now = await session.scalar(select(func.now()))

    job = await load_job(sessions, job_id)
    event = await load_outbox_event(sessions, job_id)
    assert (job.status, job.attempts, job.lease_expires_at) == (JobStatus.RETRY_WAIT, 0, None)
    assert job.last_error == "JobPostponed: the stream is live"
    assert database_now is not None
    # Between half the configured wait and all of it, with its message due then.
    waited_minutes = (job.available_at - database_now).total_seconds() / 60
    assert 30 <= waited_minutes <= 60
    assert (event.available_at, event.published_at) == (job.available_at, None)
    assert await _claim(sessions, job_id, settings) is None  # not before it is due

    await make_due(sessions, job_id)
    next_lease = await _claim_or_fail(sessions, job_id, settings)
    assert next_lease.attempt == 1


async def test_wi017_c4_a_job_postponed_for_longer_than_the_limit_fails_for_good(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    settings = job_settings.model_copy(update={"job_postpone_max_hours": 24})
    job_id = await enqueue_noop_job(sessions)
    lease = await _claim_or_fail(sessions, job_id, settings)
    async with sessions.begin() as session:
        await postpone_job(session, lease, JobPostponed("the stream is live"), settings)
    # A day and an hour later, it is still live.
    async with sessions.begin() as session:
        await session.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id)
            .values(postponed_since=ProcessingJob.postponed_since - timedelta(hours=25))
        )
    await make_due(sessions, job_id)
    lease = await _claim_or_fail(sessions, job_id, settings)

    async with sessions.begin() as session:
        await postpone_job(session, lease, JobPostponed("the stream is live"), settings)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.FAILED, 1)
    assert job.last_error == ("postponed for more than 24 hours; JobPostponed: the stream is live")
    assert job.finished_at is not None


async def test_wi017_c4_a_job_that_was_queued_long_ago_may_still_wait_from_its_first_postponement(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    """A long queue (one transcription at a time) does not use up the time a job may stay postponed."""
    settings = job_settings.model_copy(update={"job_postpone_max_hours": 24})
    job_id = await enqueue_noop_job(sessions)
    async with sessions.begin() as session:
        await session.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id)
            .values(created_at=func.now() - timedelta(hours=25))
        )
    lease = await _claim_or_fail(sessions, job_id, settings)

    async with sessions.begin() as session:
        await postpone_job(session, lease, JobPostponed("YouTube asked for a bot check"), settings)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.RETRY_WAIT, 0)
    assert job.postponed_since is not None


async def test_wi017_c4_a_stale_worker_cannot_postpone_the_job(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    stale = await _claim_or_fail(sessions, job_id, job_settings)
    await age_lease(sessions, job_id)
    await _reclaim(sessions, job_settings)
    await make_due(sessions, job_id)
    await _claim_or_fail(sessions, job_id, job_settings)

    with pytest.raises(LeaseLost):
        async with sessions.begin() as session:
            await postpone_job(session, stale, JobPostponed("the stream is live"), job_settings)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.RUNNING, 2)


async def test_wi026_c1_each_way_an_attempt_fails_records_its_error_class_and_success_clears_it(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    """What administrators see of a failure is its class, never its message (WI-026 C1, C2)."""
    failed = await enqueue_noop_job(sessions)
    lease = await _claim_or_fail(sessions, failed, job_settings)
    async with sessions.begin() as session:
        await fail_job(session, lease, PermanentJobError("quotes outside text"), job_settings)

    reclaimed = await enqueue_noop_job(sessions)
    await _claim_or_fail(sessions, reclaimed, job_settings)
    await age_lease(sessions, reclaimed)
    await _reclaim(sessions, job_settings)

    postponed = await enqueue_noop_job(sessions)
    lease = await _claim_or_fail(sessions, postponed, job_settings)
    async with sessions.begin() as session:
        await postpone_job(session, lease, JobPostponed("a live stream"), job_settings)

    retried_then_done = await enqueue_noop_job(sessions)
    lease = await _claim_or_fail(sessions, retried_then_done, job_settings)
    async with sessions.begin() as session:
        await fail_job(session, lease, RuntimeError("the network dropped"), job_settings)
    assert (await load_job(sessions, retried_then_done)).last_error_class == "RuntimeError"
    await make_due(sessions, retried_then_done)
    lease = await _claim_or_fail(sessions, retried_then_done, job_settings)
    async with sessions.begin() as session:
        await complete_job(session, lease)

    assert (await load_job(sessions, failed)).last_error_class == "PermanentJobError"
    assert (await load_job(sessions, reclaimed)).last_error_class == "LeaseExpired"
    assert (await load_job(sessions, postponed)).last_error_class == "JobPostponed"
    assert (await load_job(sessions, retried_then_done)).last_error_class is None
