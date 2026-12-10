"""The discovery job's work: discover its sync runs' windows on one channel and save what was found, once (FR-04 to FR-07).

A job usually has one run. The scheduler gives the runs of several users on
the same channel with the same window one job (FR-05: coalesced), so YouTube
is asked once for all of them, and each run is then completed on its own.
A scheduled catch-up whose window holds more uploads than YouTube will list
falls back to the usual lookback and says so, rather than fail at every
check (§17.4: bound downtime backfill, surface incomplete coverage).

The job asks YouTube with no transaction open. What it found is saved by the
function it returns, which the worker runs in the transaction that marks the
job succeeded, after checking the lease (`jobs/worker.py`): the videos, their
processing jobs, the runs' outcomes and the subscriptions' marks are written
with the job's success or not at all. A worker that lost its job saves
nothing, and a retry after a crash covers the same, frozen, windows again.

A run marks only its own subscription: another user's run on the same
channel never completes this one's first sync (FR-05). Only initial and
scheduled runs move the watermark; a manual run covers dates the user chose,
which say nothing about what was missed in between.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.accounts.tables import User
from nt2w.accounts.timezones import user_timezone
from nt2w.channels.tables import (
    Channel,
    Subscription,
    SyncRequest,
    SyncRun,
    SyncStatus,
    SyncTrigger,
)
from nt2w.core.settings import JobSettings
from nt2w.discovery.finding import find_uploads
from nt2w.discovery.saving import VideoSaved, save_uploads
from nt2w.discovery.sources import TooManyUploads, Upload, UploadSource
from nt2w.discovery.windows import SyncWindow, may_be_in_window, scheduled_window
from nt2w.jobs.service import Lease, PermanentJobError, hold_lease
from nt2w.jobs.worker import SaveResult

logger = structlog.stdlib.get_logger(__name__)

# Enough to tell one failure from another; the full detail is in the logs.
LAST_ERROR_MAX_LENGTH = 1000


class SubscriptionResumed(Exception):
    """A subscription was resumed while its run was being cancelled: the job is retried instead."""


async def run_sync(
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    sources: Sequence[UploadSource],
    lease: Lease,
    *,
    on_video_saved: VideoSaved | None = None,
) -> SaveResult | None:
    """Discover the job's runs' windows for their channel; return what saves the outcome.

    Returns None when there is nothing to save: an earlier attempt finished
    the runs, and this is a duplicate message. `on_video_saved` is called with
    each video saved, in the same transaction (see `save_uploads`).

    Raises:
        PermanentJobError: the window holds more uploads than a source will
            list; the runs are recorded as failed and the job is not retried.
        Exception: YouTube could not be read (`SourceUnavailable`), or
            anything else went wrong; the job is retried, and on its last
            attempt the runs are recorded as failed first.
    """
    async with sessions() as session:
        runs = list(
            await session.scalars(
                select(SyncRun)
                .where(SyncRun.job_id == lease.job_id, SyncRun.status == SyncStatus.PENDING)
                .order_by(SyncRun.id)
            )
        )
        if not runs:
            return None
        run_ids = [run.id for run in runs]
        enabled_subscriptions = set(
            await session.scalars(
                select(Subscription.id).where(
                    Subscription.id.in_([run.subscription_id for run in runs]),
                    Subscription.enabled,
                )
            )
        )
        if not any(run.subscription_id in enabled_subscriptions for run in runs):
            return _cancel(run_ids)
        channel = await session.get_one(Channel, runs[0].channel_id)
        youtube_channel_id = channel.youtube_channel_id
        trigger = await session.scalar(
            select(SyncRequest.trigger_type).where(SyncRequest.id == runs[0].request_id)
        )
        # Every run's window, paused ones too, so that one resumed meanwhile is covered.
        window = SyncWindow(
            start=min(run.window_start for run in runs), end=max(run.window_end for run in runs)
        )
        # For the fallback lookback. Runs share a job only when their users'
        # lookbacks start at the same moment (scheduling/tick.py), so the
        # first run's user's local dates give everyone's.
        timezone = user_timezone(
            await session.get_one(User, runs[0].user_id), settings.default_timezone
        )

    try:
        uploads, shortened_to = await _find(
            settings,
            sources,
            youtube_channel_id,
            window,
            timezone,
            is_scheduled=trigger == SyncTrigger.SCHEDULED,
        )
    except TooManyUploads as failure:
        await _record_failure(sessions, lease, run_ids, failure)
        raise PermanentJobError(str(failure)) from failure
    except Exception as failure:
        if lease.attempt >= settings.job_max_attempts:
            await _record_failure(sessions, lease, run_ids, failure)
        raise

    async def save_discovered(session: AsyncSession) -> None:
        await _save_success(session, run_ids, uploads, shortened_to, on_video_saved)

    return save_discovered


async def _find(
    settings: JobSettings,
    sources: Sequence[UploadSource],
    youtube_channel_id: str,
    window: SyncWindow,
    runs_timezone: ZoneInfo,
    *,
    is_scheduled: bool,
) -> tuple[list[Upload], datetime | None]:
    """The uploads in the window, and where it was shortened to, if it was.

    A scheduled window that holds more uploads than a source will list (a
    catch-up on a busy channel) is looked at again from the usual three-date
    lookback only, in the local dates of `runs_timezone`. The run then says
    it was shortened, so that the gap is shown and a check of the earlier
    dates can fill it.

    Raises:
        TooManyUploads: even the shorter window holds too many, or the run
            was not scheduled.
    """
    include_shorts = settings.discovery_include_shorts
    try:
        found = await find_uploads(
            sources, youtube_channel_id, window, include_shorts=include_shorts
        )
        return found, None
    except TooManyUploads:
        lookback, _ = scheduled_window(
            window.end, window.end, runs_timezone, settings.sync_max_days
        )
        if not is_scheduled or lookback.start <= window.start:
            raise
    found = await find_uploads(sources, youtube_channel_id, lookback, include_shorts=include_shorts)
    return found, lookback.start


def _cancel(run_ids: list[uuid.UUID]) -> SaveResult:
    """Return what cancels runs whose subscriptions were all paused or removed; YouTube is not asked.

    Each subscription is checked again under its row lock, which resuming also
    takes. While this job is active, resuming queues no initial run of its own,
    so a subscription resumed meanwhile fails the save with `SubscriptionResumed`:
    the job is retried and the run kept, rather than the first sync lost.
    """

    async def cancel(session: AsyncSession) -> None:
        for run_id in run_ids:
            run = await session.get_one(SyncRun, run_id)
            if await _is_enabled(session, run):
                raise SubscriptionResumed(f"subscription {run.subscription_id} was resumed")
            _end(run, SyncStatus.CANCELLED)
        logger.info("sync runs cancelled: subscriptions paused or removed", runs=len(run_ids))

    return cancel


async def _save_success(
    session: AsyncSession,
    run_ids: list[uuid.UUID],
    uploads: list[Upload],
    shortened_to: datetime | None,
    on_video_saved: VideoSaved | None,
) -> None:
    """Save the videos once, then complete each run with its own window, or cancel it if paused."""
    runs = [await session.get_one(SyncRun, run_id) for run_id in run_ids]
    queued = await save_uploads(session, runs[0].channel_id, uploads, on_video_saved)
    for run in runs:
        if not await _is_enabled(session, run):
            _end(run, SyncStatus.CANCELLED)
            continue
        if shortened_to is not None and shortened_to > run.window_start:
            run.window_start = shortened_to
            run.window_shortened = True
        own_window = SyncWindow(run.window_start, run.window_end)
        _end(run, SyncStatus.SUCCEEDED)
        run.discovered_count = sum(
            may_be_in_window(upload.publication, own_window) for upload in uploads
        )
        await _mark_subscription(session, run)
    logger.info("sync runs succeeded", runs=len(runs), discovered=len(uploads), queued=queued)


async def _is_enabled(session: AsyncSession, run: SyncRun) -> bool:
    """Whether the run's subscription still exists and is not paused, read under its row lock."""
    if run.subscription_id is None:
        return False
    enabled = await session.scalar(
        select(Subscription.enabled).where(Subscription.id == run.subscription_id).with_for_update()
    )
    return bool(enabled)


async def _mark_subscription(session: AsyncSession, run: SyncRun) -> None:
    """Record what a successful initial or scheduled run covered; a manual run marks nothing."""
    trigger = await session.scalar(
        select(SyncRequest.trigger_type).where(SyncRequest.id == run.request_id)
    )
    if trigger == SyncTrigger.MANUAL:
        return
    marks = {
        # The watermark: the window's end, never moved back. GREATEST ignores
        # NULL, so a first watermark is simply the window's end.
        "last_successful_discovery_at": func.greatest(
            Subscription.last_successful_discovery_at, run.window_end
        )
    }
    if trigger == SyncTrigger.INITIAL:
        marks["initial_sync_completed_at"] = func.coalesce(
            Subscription.initial_sync_completed_at, func.now()
        )
    await session.execute(
        update(Subscription).where(Subscription.id == run.subscription_id).values(marks)
    )


def _end(run: SyncRun, status: SyncStatus) -> None:
    run.status = status
    run.completed_at = func.now()


async def _record_failure(
    sessions: async_sessionmaker[AsyncSession],
    lease: Lease,
    run_ids: list[uuid.UUID],
    failure: Exception,
) -> None:
    """Mark the runs failed before the job's last attempt fails, while the lease still holds.

    A run whose subscription was paused or removed meanwhile is cancelled
    instead: nobody is waiting for it.
    """
    async with sessions.begin() as session:
        await hold_lease(session, lease)
        for run_id in run_ids:
            run = await session.get_one(SyncRun, run_id)
            if not await _is_enabled(session, run):
                _end(run, SyncStatus.CANCELLED)
                continue
            _end(run, SyncStatus.FAILED)
            run.last_error = (str(failure) or type(failure).__name__)[:LAST_ERROR_MAX_LENGTH]
