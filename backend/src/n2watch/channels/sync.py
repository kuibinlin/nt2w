"""Synchronising a subscription: its sync runs and the discovery job that does each (FR-04, FR-05).

Following a channel starts its initial sync: a run over the three local
calendar dates ending at that moment, and a discovery job for it, written in
the same transaction as the subscription. The job asks YouTube with no
transaction open, then saves the videos, queues their processing, finishes
the run and marks the subscription in one transaction that holds the job's
lease, so a worker that lost the job saves nothing, and a retry after a crash
before that commit covers the same window again.

A run marks only its own subscription: another user's run on the same
channel never completes this one's first sync (FR-05).
"""

import uuid
from collections.abc import Sequence
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.channels.tables import Channel, Subscription, SyncRun, SyncStatus, SyncTrigger
from n2watch.core.settings import JobSettings
from n2watch.discovery.finding import find_uploads
from n2watch.discovery.saving import save_uploads
from n2watch.discovery.sources import SourceUnavailable, UploadSource
from n2watch.discovery.windows import SyncWindow, initial_sync_window
from n2watch.jobs.service import Lease, enqueue_job, hold_lease
from n2watch.jobs.tables import JobStage

logger = structlog.stdlib.get_logger(__name__)

# Enough to tell one failure from another; the full detail is in the logs.
LAST_ERROR_MAX_LENGTH = 1000


async def start_initial_sync(
    session: AsyncSession, subscription: Subscription, user_timezone: ZoneInfo
) -> None:
    """Queue the subscription's first sync, unless one is already queued or running.

    The window is frozen now: from local midnight two dates ago up to this
    transaction's start. Works in the caller's transaction.
    """
    job_id = await enqueue_job(session, JobStage.DISCOVERY, f"discovery:initial:{subscription.id}")
    if job_id is None:
        return  # the subscription's initial sync is already waiting or running
    run_start = await session.scalar(select(func.now()))
    assert run_start is not None
    window = initial_sync_window(run_start, user_timezone)
    session.add(
        SyncRun(
            user_id=subscription.user_id,
            channel_id=subscription.channel_id,
            subscription_id=subscription.id,
            job_id=job_id,
            trigger_type=SyncTrigger.INITIAL,
            window_start=window.start,
            window_end=window.end,
            started_at=run_start,
        )
    )


async def run_sync(
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    sources: Sequence[UploadSource],
    lease: Lease,
) -> None:
    """The discovery job's work: discover the run's window and save what was found, once.

    Raises:
        SourceUnavailable: YouTube could not be read; the job is retried, and
            on its last attempt the run is recorded as failed first.
        LeaseLost: the job was taken over; nothing was saved.
    """
    async with sessions.begin() as session:
        run = await session.scalar(select(SyncRun).where(SyncRun.job_id == lease.job_id))
        if run is None or run.status != SyncStatus.PENDING:
            return  # an earlier attempt finished it: a duplicate message
        subscription = (
            await session.get(Subscription, run.subscription_id) if run.subscription_id else None
        )
        if subscription is None or not subscription.enabled:
            await hold_lease(session, lease)
            run.status = SyncStatus.CANCELLED
            run.completed_at = func.now()
            logger.info("sync run cancelled: subscription paused or removed", run_id=str(run.id))
            return
        channel = await session.get_one(Channel, run.channel_id)
        run_id, channel_id = run.id, run.channel_id
        youtube_channel_id = channel.youtube_channel_id
        window = SyncWindow(run.window_start, run.window_end)

    try:
        uploads = await find_uploads(
            sources, youtube_channel_id, window, include_shorts=settings.discovery_include_shorts
        )
    except SourceUnavailable as failure:
        if lease.attempt >= settings.job_max_attempts:
            await _record_failure(sessions, lease, run_id, failure)
        raise

    async with sessions.begin() as session:
        await hold_lease(session, lease)
        queued = await save_uploads(session, channel_id, uploads)
        run = await session.get_one(SyncRun, run_id)
        run.status = SyncStatus.SUCCEEDED
        run.completed_at = func.now()
        run.discovered_count = len(uploads)
        if run.subscription_id is not None:
            await _mark_discovered(session, run.subscription_id, window)
    logger.info("sync run succeeded", run_id=str(run_id), discovered=len(uploads), queued=queued)


async def _mark_discovered(
    session: AsyncSession, subscription_id: uuid.UUID, window: SyncWindow
) -> None:
    """Record the first sync as done, and move the watermark to the window's end, never back."""
    await session.execute(
        update(Subscription)
        .where(Subscription.id == subscription_id)
        .values(
            initial_sync_completed_at=func.coalesce(
                Subscription.initial_sync_completed_at, func.now()
            ),
            # GREATEST ignores NULL, so a first watermark is simply the window's end.
            last_successful_discovery_at=func.greatest(
                Subscription.last_successful_discovery_at, window.end
            ),
        )
    )


async def _record_failure(
    sessions: async_sessionmaker[AsyncSession],
    lease: Lease,
    run_id: uuid.UUID,
    failure: SourceUnavailable,
) -> None:
    async with sessions.begin() as session:
        await hold_lease(session, lease)
        run = await session.get_one(SyncRun, run_id)
        run.status = SyncStatus.FAILED
        run.completed_at = func.now()
        run.last_error = str(failure)[:LAST_ERROR_MAX_LENGTH]
