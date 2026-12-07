"""The discovery job's work: discover one sync run's window and save what was found, once (FR-04, FR-07).

The job asks YouTube with no transaction open. What it found is saved by the
function it returns, which the worker runs in the transaction that marks the
job succeeded, after checking the lease (`jobs/worker.py`): the videos, their
processing jobs, the run's outcome and the subscription's marks are written
with the job's success or not at all. A worker that lost its job saves
nothing, and a retry after a crash covers the same, frozen, window again.

A run marks only its own subscription: another user's run on the same
channel never completes this one's first sync (FR-05).
"""

import uuid
from collections.abc import Sequence

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.channels.tables import Channel, Subscription, SyncRun, SyncStatus
from n2watch.core.settings import JobSettings
from n2watch.discovery.finding import find_uploads
from n2watch.discovery.saving import save_uploads
from n2watch.discovery.sources import TooManyUploads, Upload, UploadSource
from n2watch.discovery.windows import SyncWindow
from n2watch.jobs.service import Lease, PermanentJobError, hold_lease
from n2watch.jobs.worker import SaveResult

logger = structlog.stdlib.get_logger(__name__)

# Enough to tell one failure from another; the full detail is in the logs.
LAST_ERROR_MAX_LENGTH = 1000


class SubscriptionResumed(Exception):
    """The subscription was resumed while its run was being cancelled: the job is retried instead."""


async def run_sync(
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    sources: Sequence[UploadSource],
    lease: Lease,
) -> SaveResult | None:
    """Discover the run's window for its channel; return what saves the outcome.

    Returns None when there is nothing to save: an earlier attempt finished
    the run, and this is a duplicate message.

    Raises:
        PermanentJobError: the window holds more uploads than a source will
            list; the run is recorded as failed and the job is not retried.
        Exception: YouTube could not be read (`SourceUnavailable`), or
            anything else went wrong; the job is retried, and on its last
            attempt the run is recorded as failed first.
    """
    async with sessions() as session:
        run = await session.scalar(select(SyncRun).where(SyncRun.job_id == lease.job_id))
        if run is None or run.status != SyncStatus.PENDING:
            return None
        subscription = (
            await session.get(Subscription, run.subscription_id) if run.subscription_id else None
        )
        run_id = run.id
        if subscription is None or not subscription.enabled:
            return _cancel(run_id)
        channel = await session.get_one(Channel, run.channel_id)
        youtube_channel_id = channel.youtube_channel_id
        window = SyncWindow(run.window_start, run.window_end)

    try:
        uploads = await find_uploads(
            sources, youtube_channel_id, window, include_shorts=settings.discovery_include_shorts
        )
    except TooManyUploads as failure:
        await _record_failure(sessions, lease, run_id, failure)
        raise PermanentJobError(str(failure)) from failure
    except Exception as failure:
        if lease.attempt >= settings.job_max_attempts:
            await _record_failure(sessions, lease, run_id, failure)
        raise

    async def save_discovered(session: AsyncSession) -> None:
        await _save_success(session, run_id, uploads)

    return save_discovered


def _cancel(run_id: uuid.UUID) -> SaveResult:
    """What ends a run whose subscription was paused or removed before discovery: no YouTube asked.

    The subscription is checked again under its row lock. Resuming takes the
    same lock, and while this job is active it queues no run of its own; so
    a subscription resumed in the meantime keeps this run, retried, rather
    than lose its first sync.
    """

    async def cancel(session: AsyncSession) -> None:
        run = await session.get_one(SyncRun, run_id)
        if run.subscription_id is not None:
            enabled = await session.scalar(
                select(Subscription.enabled)
                .where(Subscription.id == run.subscription_id)
                .with_for_update()
            )
            if enabled:
                raise SubscriptionResumed(f"subscription {run.subscription_id} was resumed")
        run.status = SyncStatus.CANCELLED
        run.completed_at = func.now()
        logger.info("sync run cancelled: subscription paused or removed", run_id=str(run_id))

    return cancel


async def _save_success(session: AsyncSession, run_id: uuid.UUID, uploads: list[Upload]) -> None:
    run = await session.get_one(SyncRun, run_id)
    queued = await save_uploads(session, run.channel_id, uploads)
    run.status = SyncStatus.SUCCEEDED
    run.completed_at = func.now()
    run.discovered_count = len(uploads)
    if run.subscription_id is not None:
        await session.execute(
            update(Subscription)
            .where(Subscription.id == run.subscription_id)
            .values(
                initial_sync_completed_at=func.coalesce(
                    Subscription.initial_sync_completed_at, func.now()
                ),
                # The watermark: the window's end, never moved back. GREATEST
                # ignores NULL, so a first watermark is simply the window's end.
                last_successful_discovery_at=func.greatest(
                    Subscription.last_successful_discovery_at, run.window_end
                ),
            )
        )
    logger.info("sync run succeeded", run_id=str(run_id), discovered=len(uploads), queued=queued)


async def _record_failure(
    sessions: async_sessionmaker[AsyncSession],
    lease: Lease,
    run_id: uuid.UUID,
    failure: Exception,
) -> None:
    """Mark the run failed before the job's last attempt fails, while the lease still holds."""
    async with sessions.begin() as session:
        await hold_lease(session, lease)
        run = await session.get_one(SyncRun, run_id)
        run.status = SyncStatus.FAILED
        run.completed_at = func.now()
        run.last_error = (str(failure) or type(failure).__name__)[:LAST_ERROR_MAX_LENGTH]
