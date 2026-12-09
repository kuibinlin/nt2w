"""A job's life in PostgreSQL: enqueue, claim under a lease, beat, and end in success, retry or failure.

Every function works inside the caller's transaction and never commits, so a
job and its outbox event are written with the state change that caused them,
and a worker's outcome is written with its result. Times come from
PostgreSQL's clock (`now()`), so workers on different hosts agree on when a
lease expires.

A worker's writes are fenced: they take effect only while its lease's fencing
token is still the job's latest. A worker that lost its job, because its lease
expired and the job was reclaimed, raises `LeaseLost` instead of writing.

A job ends an attempt in one of four ways: it succeeds; it fails (retried
after a delay until its attempts run out, or at once for good when the failure
would recur); it is postponed, because what it needs is not there yet, without
using up the attempt; or its worker gives it back unfinished because it is
stopping.
"""

import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from nt2w.core.settings import JobSettings
from nt2w.jobs.tables import (
    WAITING_STATUSES,
    JobStage,
    JobStatus,
    OutboxEvent,
    ProcessingJob,
)

# Jobs handled per dispatcher pass, so that one pass stays short.
RECLAIM_BATCH_SIZE = 100

# Enough to tell one error from another; the full traceback is in the logs.
LAST_ERROR_MAX_LENGTH = 1000

LEASE_EXPIRED = "lease expired"
LEASE_EXPIRED_CLASS = "LeaseExpired"


@dataclass(frozen=True)
class Lease:
    """A worker's claim on one attempt at a job."""

    job_id: uuid.UUID
    fencing_token: int
    attempt: int
    video_id: uuid.UUID | None  # the video the job is for, if it is about one


class LeaseLost(Exception):
    """The job is no longer this worker's: its lease expired and the job was reclaimed."""

    def __init__(self, lease: Lease) -> None:
        super().__init__(f"job {lease.job_id} is no longer held by attempt {lease.attempt}")


class PermanentJobError(Exception):
    """Raised by work whose failure would recur on every attempt: the job fails at once, not retried.

    For example an alignment that does not match the recognised text (ADR-0008):
    trying again would repeat the same work and fail the same way. Any other
    exception counts as transient and is retried (ADR-0005).
    """


class JobPostponed(Exception):
    """Raised by work that cannot be done yet, for a reason outside the job that will last a while.

    For example a live stream whose recording is not available yet, or a
    summary model the server does not have (ADR-0013). Retrying after the
    usual short delays would use up the attempts in minutes, so the job waits
    `NT2W_JOB_POSTPONE_MINUTES` instead, without using the attempt; once the
    job is older than `NT2W_JOB_POSTPONE_MAX_HOURS` it fails for good, so
    nothing waits forever (FR-08). The message says why, for administrators.
    """


class RetryAfter(Exception):
    """Raised by work that failed for now and was told how long to wait: the next attempt is not sooner.

    A platform that answers "too many requests, retry after 35 seconds" is
    honoured (spec §17.3): the retry waits the longer of that and the usual
    backoff. Its last attempt still fails the job for good.
    """

    def __init__(self, message: str, retry_after_seconds: int) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


async def enqueue_job(
    session: AsyncSession, stage: JobStage, job_key: str, *, video_id: uuid.UUID | None = None
) -> uuid.UUID | None:
    """Add a job and its outbox event to the caller's transaction.

    Returns the new job's ID, or None when a unique index refuses it, in which
    case nothing is added: the key already has an active job, which will do the
    work, or the video already has a `process_video` job that has not failed
    (FR-08).
    """
    job_id: uuid.UUID | None = await session.scalar(
        insert(ProcessingJob)
        .values(
            id=uuid.uuid4(),
            job_key=job_key,
            stage=stage,
            status=JobStatus.QUEUED,
            video_id=video_id,
        )
        # No conflict target: either unique index (one active job per key, one
        # processing job per video) means the job is already there.
        .on_conflict_do_nothing()
        .returning(ProcessingJob.id)
    )
    if job_id is None:
        return None
    await session.execute(insert(OutboxEvent).values(job_id=job_id))
    return job_id


async def claim_job(
    session: AsyncSession,
    job_id: uuid.UUID,
    settings: JobSettings,
    *,
    stage: str | None = None,
) -> Lease | None:
    """Take the job for one attempt, if it is waiting and due, and of `stage` when one is given.

    One conditional update, so that of two workers claiming at once only one
    succeeds. Returns None for a job that is running, finished, not yet due or
    unknown: a duplicate or early message, which the caller drops. A worker
    names its stage, so that a message that reached the wrong stream leaves
    the job untouched rather than marking it done with the wrong work.
    """
    conditions = [
        ProcessingJob.id == job_id,
        ProcessingJob.status.in_(WAITING_STATUSES),
        ProcessingJob.available_at <= func.now(),
    ]
    if stage is not None:
        conditions.append(ProcessingJob.stage == stage)
    claimed = await session.execute(
        update(ProcessingJob)
        .where(*conditions)
        .values(
            status=JobStatus.RUNNING,
            attempts=ProcessingJob.attempts + 1,
            fencing_token=ProcessingJob.fencing_token + 1,
            claimed_at=func.now(),
            heartbeat_at=func.now(),
            lease_expires_at=_seconds_from_now(settings.job_lease_seconds),
        )
        .returning(ProcessingJob.fencing_token, ProcessingJob.attempts, ProcessingJob.video_id)
    )
    row = claimed.one_or_none()
    if row is None:
        return None
    return Lease(
        job_id=job_id,
        fencing_token=row.fencing_token,
        attempt=row.attempts,
        video_id=row.video_id,
    )


async def extend_lease(session: AsyncSession, lease: Lease, settings: JobSettings) -> bool:
    """Beat: push the lease's expiry forward. False when the job is no longer this lease's."""
    extended = await session.execute(
        update(ProcessingJob)
        .where(*_held_by(lease))
        .values(
            heartbeat_at=func.now(),
            lease_expires_at=_seconds_from_now(settings.job_lease_seconds),
        )
        .returning(ProcessingJob.id)
    )
    return extended.one_or_none() is not None


async def hold_lease(session: AsyncSession, lease: Lease) -> None:
    """Check that the lease still holds, and keep the job's row locked until the transaction ends.

    Work that writes its result itself calls this first in the transaction
    that writes it, so that a worker which lost its job saves nothing, and the
    dispatcher cannot reclaim the job while the result is being written.

    Raises:
        LeaseLost: the job is no longer this lease's; the transaction must not commit.
    """
    await _lock_held_job(session, lease)


async def complete_job(session: AsyncSession, lease: Lease) -> None:
    """Mark the job succeeded, in the transaction that writes its result.

    Raises:
        LeaseLost: the job is no longer this lease's; the transaction must not commit.
    """
    job = await _lock_held_job(session, lease)
    job.status = JobStatus.SUCCEEDED
    job.finished_at = func.now()
    job.lease_expires_at = None
    job.last_error = None
    job.last_error_class = None


async def fail_job(
    session: AsyncSession, lease: Lease, error: BaseException, settings: JobSettings
) -> None:
    """End this attempt in failure: retry after a delay, or fail for good after the last attempt.

    Raises:
        LeaseLost: the job is no longer this lease's; the transaction must not commit.
    """
    job = await _lock_held_job(session, lease)
    description = f"{type(error).__name__}: {error}"[:LAST_ERROR_MAX_LENGTH]
    await _end_failed_attempt(
        session,
        job,
        description,
        type(error).__name__,
        settings,
        permanent=isinstance(error, PermanentJobError),
        not_before_seconds=error.retry_after_seconds if isinstance(error, RetryAfter) else 0,
    )


async def postpone_job(
    session: AsyncSession, lease: Lease, reason: JobPostponed, settings: JobSettings
) -> None:
    """Make the job wait without using up this attempt, or fail it for good once it has waited too long.

    How long it has waited counts from its first postponement, not from when
    it was queued: a job that waited in a long queue has not yet waited for
    its cause. The wait has jitter, as retries do, so that jobs postponed
    together (a bot check on every download, say) do not all come back together.

    Raises:
        LeaseLost: the job is no longer this lease's; the transaction must not commit.
    """
    job = await _lock_held_job(session, lease)
    description = f"{type(reason).__name__}: {reason}"[:LAST_ERROR_MAX_LENGTH]
    waiting_since = func.coalesce(ProcessingJob.postponed_since, func.now())
    waited_too_long = await session.scalar(
        select(waiting_since < _seconds_from_now(-settings.job_postpone_max_hours * 3600)).where(
            ProcessingJob.id == job.id
        )
    )
    if waited_too_long:
        await _end_failed_attempt(
            session,
            job,
            f"postponed for more than {settings.job_postpone_max_hours} hours; {description}",
            type(reason).__name__,
            settings,
            permanent=True,
        )
        return

    wait_seconds = settings.job_postpone_minutes * 60 * (1 + random.random()) / 2
    retry_at = _seconds_from_now(wait_seconds)
    job.status = JobStatus.RETRY_WAIT
    job.attempts -= 1
    job.postponed_since = waiting_since
    job.available_at = retry_at
    job.lease_expires_at = None
    job.last_error = description
    job.last_error_class = type(reason).__name__
    await _rearm_event(session, job.id, available_at=retry_at)


async def release_job(session: AsyncSession, lease: Lease) -> None:
    """Give the job back unfinished, as if this attempt had not been made: its worker is stopping.

    A redeploy stops workers in the middle of long jobs, and must not use up
    their attempts (spec §19.9, AC-31). The job is queued again, due at once,
    and its message is sent again at once.

    Raises:
        LeaseLost: the job is no longer this lease's; the transaction must not commit.
    """
    job = await _lock_held_job(session, lease)
    job.status = JobStatus.QUEUED
    job.attempts -= 1
    job.available_at = func.now()
    job.lease_expires_at = None
    await _rearm_event(session, job.id, available_at=func.now())


async def resend_job(session: AsyncSession, job_id: uuid.UUID) -> None:
    """Send a waiting job's message again: a stopping worker received it, but will not run it.

    Its message is acknowledged when the worker returns, so without this the
    job would wait for `rearm_unanswered_events` (spec §19.9, AC-31).
    """
    still_waiting = select(ProcessingJob.id).where(
        ProcessingJob.id == job_id, ProcessingJob.status.in_(WAITING_STATUSES)
    )
    await session.execute(
        update(OutboxEvent).where(OutboxEvent.job_id.in_(still_waiting)).values(published_at=None)
    )


async def reclaim_expired_leases(session: AsyncSession, settings: JobSettings) -> int:
    """Take back jobs whose worker stopped beating, counting the lost attempt. Returns how many.

    Rows another transaction has locked, such as a worker saving its outcome
    right now, are skipped and looked at again on the next pass.
    """
    expired = await session.scalars(
        select(ProcessingJob)
        .where(
            ProcessingJob.status == JobStatus.RUNNING,
            ProcessingJob.lease_expires_at < func.now(),
        )
        .limit(RECLAIM_BATCH_SIZE)
        .with_for_update(skip_locked=True)
    )
    jobs = list(expired)
    for job in jobs:
        await _end_failed_attempt(session, job, LEASE_EXPIRED, LEASE_EXPIRED_CLASS, settings)
    return len(jobs)


async def rearm_unanswered_events(session: AsyncSession, settings: JobSettings) -> int:
    """Send again the messages of jobs still waiting long after their message was published.

    Redis may have lost the message (a restart without its data, or the last
    second before a crash, which AOF does not keep). A duplicate costs nothing:
    the claim lets only one message run the job. Returns how many were re-armed.
    """
    still_waiting = select(ProcessingJob.id).where(
        ProcessingJob.status.in_(WAITING_STATUSES),
        ProcessingJob.available_at <= func.now(),
    )
    rearmed = await session.execute(
        update(OutboxEvent)
        .where(
            OutboxEvent.published_at < _seconds_from_now(-settings.job_redelivery_seconds),
            OutboxEvent.job_id.in_(still_waiting),
        )
        .values(published_at=None)
        .returning(OutboxEvent.job_id)
    )
    return len(rearmed.all())


def retry_delay_seconds(
    attempt: int, *, base_seconds: int, max_seconds: int, jitter: float
) -> float:
    """The wait after failed attempt `attempt` (1, 2, …): doubling from the base, capped, with jitter.

    `jitter` is a number in [0, 1). The delay falls between half the capped
    value and the whole of it, so jobs that failed together do not all come back
    together.
    """
    doubling: int = 2 ** (attempt - 1)
    capped = min(max_seconds, base_seconds * doubling)
    return capped * (1 + jitter) / 2


async def _end_failed_attempt(
    session: AsyncSession,
    job: ProcessingJob,
    description: str,
    error_class: str,
    settings: JobSettings,
    *,
    permanent: bool = False,
    not_before_seconds: int = 0,
) -> None:
    job.last_error = description
    job.last_error_class = error_class
    job.lease_expires_at = None
    if permanent or job.attempts >= settings.job_max_attempts:
        job.status = JobStatus.FAILED
        job.finished_at = func.now()
        return

    delay_seconds = retry_delay_seconds(
        job.attempts,
        base_seconds=settings.job_retry_base_seconds,
        max_seconds=settings.job_retry_max_seconds,
        jitter=random.random(),
    )
    retry_at = _seconds_from_now(max(delay_seconds, not_before_seconds))
    job.status = JobStatus.RETRY_WAIT
    job.available_at = retry_at
    await _rearm_event(session, job.id, available_at=retry_at)


async def _rearm_event(
    session: AsyncSession, job_id: uuid.UUID, *, available_at: ColumnElement[datetime]
) -> None:
    """Make the job's outbox event due to be published again, at `available_at`."""
    await session.execute(
        update(OutboxEvent)
        .where(OutboxEvent.job_id == job_id)
        .values(available_at=available_at, published_at=None)
    )


async def _lock_held_job(session: AsyncSession, lease: Lease) -> ProcessingJob:
    """Lock the job for the rest of the transaction, if this lease still holds it."""
    job = await session.scalar(select(ProcessingJob).where(*_held_by(lease)).with_for_update())
    if job is None:
        raise LeaseLost(lease)
    return job


def _held_by(lease: Lease) -> tuple[ColumnElement[bool], ...]:
    return (
        ProcessingJob.id == lease.job_id,
        ProcessingJob.fencing_token == lease.fencing_token,
        ProcessingJob.status == JobStatus.RUNNING,
    )


def _seconds_from_now(seconds: float) -> ColumnElement[datetime]:
    return func.now() + timedelta(seconds=seconds)
