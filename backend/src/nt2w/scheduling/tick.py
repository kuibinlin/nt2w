"""The scheduler's tick: start a scheduled check for each due schedule (FR-05, §17.4, ADR-0015).

One tick is one transaction. It first takes a transaction-scoped advisory
lock, so that a second scheduler running at the same moment does nothing,
and PostgreSQL lets the lock go at commit, at rollback, or when a crashed
scheduler's connection drops. It then claims the due schedules, moves each to
its next check, and writes a sync request for each due user with a run per
subscription to check, and the discovery jobs for them: all committed
together, or, after a crash, none of it, for the next tick to do again.

The tick only triggers: no YouTube is asked here. Schedules, next checks and
watermarks are rows; the scheduler holds no state of its own.
"""

import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.accounts.tables import User, UserStatus
from nt2w.accounts.timezones import user_timezone
from nt2w.channels.sync import start_initial_sync
from nt2w.channels.tables import Subscription, SyncRequest, SyncRun, SyncTrigger
from nt2w.core.settings import Settings
from nt2w.discovery.windows import scheduled_window
from nt2w.jobs.service import enqueue_job
from nt2w.jobs.tables import JobStage, ProcessingJob
from nt2w.scheduling.check_times import next_check
from nt2w.scheduling.progress import UNFINISHED_JOB_STATUSES
from nt2w.scheduling.tables import Schedule

logger = structlog.stdlib.get_logger(__name__)

# The advisory lock only one scheduler holds at a time: a constant of our own,
# "NTW" and "SCH" in ASCII, unlikely to be taken by anything else.
SCHEDULER_LOCK_KEY = 0x4E5457_534348

# Schedules handled in one tick, so that a tick stays a short transaction.
# The rest stay due, for the next tick.
DUE_BATCH_SIZE = 500


async def run_tick(session: AsyncSession, settings: Settings) -> int | None:
    """Start the scheduled checks that are due, in the caller's transaction.

    Returns how many schedules were due, or None when another scheduler
    holds the lock and this tick did nothing.
    """
    holds_lock = await session.scalar(select(func.pg_try_advisory_xact_lock(SCHEDULER_LOCK_KEY)))
    if not holds_lock:
        return None
    tick_start = await session.scalar(select(func.now()))
    assert tick_start is not None
    await _write_default_schedules(session, settings, tick_start)

    due_schedules = list(
        await session.scalars(
            select(Schedule)
            .where(Schedule.enabled, Schedule.next_run_at <= tick_start)
            .order_by(Schedule.next_run_at)
            .limit(DUE_BATCH_SIZE)
            .with_for_update(skip_locked=True)
        )
    )
    due_users = [schedule.user_id for schedule in due_schedules]
    timezones = await _timezones(session, settings, due_users)
    for schedule in due_schedules:
        if schedule.is_default:
            # The operator may have changed the default since it was written down.
            schedule.check_times = settings.schedule_default_times
        # Missed checks coalesce: the next one is the first still to come.
        schedule.next_run_at = next_check(
            schedule.check_times,
            schedule.interval_minutes,
            timezones[schedule.user_id],
            tick_start,
        )
    subscriptions = await _subscriptions_to_check(session, due_users)
    first_synced = [
        subscription
        for subscription in subscriptions
        if subscription.last_successful_discovery_at is not None
    ]
    # A first sync that failed is tried again at each check, as following anew would.
    for subscription in subscriptions:
        if subscription.last_successful_discovery_at is None:
            await start_initial_sync(session, subscription, timezones[subscription.user_id])
    await _start_runs(session, settings, first_synced, timezones, tick_start)
    if due_schedules:
        logger.info(
            "scheduled checks started",
            runs=len(first_synced),
            first_syncs_restarted=len(subscriptions) - len(first_synced),
        )
    return len(due_schedules)


async def _write_default_schedules(
    session: AsyncSession, settings: Settings, tick_start: datetime
) -> None:
    """Give every active user who follows a channel and never saved a schedule the operator's default.

    Until a user saves their own, the default applies; it is written down
    here, the first time it is needed, so that it has a next check.
    """
    users_without_schedule = list(
        await session.scalars(
            select(User)
            .where(
                User.status == UserStatus.ACTIVE,
                select(Subscription.id)
                .where(Subscription.user_id == User.id, Subscription.enabled)
                .exists(),
                ~select(Schedule.id).where(Schedule.user_id == User.id).exists(),
            )
            .limit(DUE_BATCH_SIZE)
        )
    )
    if not users_without_schedule:
        return
    await session.execute(
        insert(Schedule)
        .values(
            [
                {
                    "id": uuid.uuid4(),
                    "user_id": user.id,
                    "check_times": settings.schedule_default_times,
                    "is_default": True,
                    "next_run_at": next_check(
                        settings.schedule_default_times,
                        None,
                        user_timezone(user, settings.default_timezone),
                        tick_start,
                    ),
                }
                for user in users_without_schedule
            ]
        )
        # The user saved one at this very moment: theirs stands.
        .on_conflict_do_nothing(index_elements=[Schedule.user_id])
    )


async def _timezones(
    session: AsyncSession, settings: Settings, user_ids: list[uuid.UUID]
) -> dict[uuid.UUID, ZoneInfo]:
    """Each user's time zone, which their check times and lookback are read in."""
    users = await session.scalars(select(User).where(User.id.in_(user_ids)))
    return {user.id: user_timezone(user, settings.default_timezone) for user in users}


async def _subscriptions_to_check(
    session: AsyncSession, user_ids: list[uuid.UUID]
) -> list[Subscription]:
    """The users' subscriptions a scheduled check covers.

    Enabled, of an active account, and with no initial or scheduled run still
    in progress: a check never overlaps another of the same subscription
    (FR-05). A skipped subscription loses nothing, because its next check
    starts at the same watermark. A pending run whose job failed is not in
    progress. One with no watermark yet is one whose first sync failed.
    """
    run_in_progress = (
        select(SyncRun.id)
        .join(SyncRequest, SyncRequest.id == SyncRun.request_id)
        .join(ProcessingJob, ProcessingJob.id == SyncRun.job_id)
        .where(
            SyncRun.subscription_id == Subscription.id,
            SyncRequest.trigger_type != SyncTrigger.MANUAL,
            ProcessingJob.status.in_(UNFINISHED_JOB_STATUSES),
        )
        .exists()
    )
    return list(
        await session.scalars(
            select(Subscription)
            .join(User, User.id == Subscription.user_id)
            .where(
                Subscription.user_id.in_(user_ids),
                Subscription.enabled,
                User.status == UserStatus.ACTIVE,
                ~run_in_progress,
            )
            .order_by(Subscription.channel_id, Subscription.user_id)
        )
    )


async def _start_runs(
    session: AsyncSession,
    settings: Settings,
    subscriptions: list[Subscription],
    timezones: dict[uuid.UUID, ZoneInfo],
    tick_start: datetime,
) -> None:
    """Write one request per user and one run per subscription, with one discovery job per channel and window.

    Runs of different users on one channel share a job when their windows
    start at the same moment, so YouTube is asked once for all of them (FR-05:
    coalesce overlapping channel discovery). A check on time starts at the
    three-date lookback, so users whose local dates begin at the same moment
    share; a catch-up after an outage starts at its watermark, and shares only
    with runs that start there too.

    Runs share a job only if their users' three-date lookbacks also start at
    the same moment: a catch-up too long to list falls back to that lookback
    (`channels/sync_job.py`), which must then be right for every run sharing
    the job, so that no user's window shows another's local midnight (FR-02).
    Each run marks its own subscription.
    """
    jobs: dict[tuple[uuid.UUID, datetime, datetime], uuid.UUID] = {}
    requests: dict[uuid.UUID, SyncRequest] = {}
    for subscription in subscriptions:
        assert subscription.last_successful_discovery_at is not None  # first synced
        timezone = timezones[subscription.user_id]
        window, is_shortened = scheduled_window(
            subscription.last_successful_discovery_at,
            tick_start,
            timezone,
            settings.sync_max_days,
        )
        lookback, _ = scheduled_window(tick_start, tick_start, timezone, settings.sync_max_days)
        shared_by = (subscription.channel_id, window.start, lookback.start)
        job_id = jobs.get(shared_by)
        if job_id is None:
            job_id = await enqueue_job(
                session,
                JobStage.DISCOVERY,
                f"discovery:scheduled:{subscription.channel_id}:{tick_start.isoformat()}:"
                f"{window.start.isoformat()}:{lookback.start.isoformat()}",
            )
            # The key holds this tick's start, and only one tick runs at a time.
            assert job_id is not None
            jobs[shared_by] = job_id
        request = requests.get(subscription.user_id)
        if request is None:
            request = SyncRequest(
                id=uuid.uuid4(),
                user_id=subscription.user_id,
                trigger_type=SyncTrigger.SCHEDULED,
                created_at=tick_start,
            )
            requests[subscription.user_id] = request
            session.add(request)
        session.add(
            SyncRun(
                request_id=request.id,
                user_id=subscription.user_id,
                channel_id=subscription.channel_id,
                subscription_id=subscription.id,
                job_id=job_id,
                window_start=window.start,
                window_end=window.end,
                window_shortened=is_shortened,
                started_at=tick_start,
            )
        )
