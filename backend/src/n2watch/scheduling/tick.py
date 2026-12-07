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
from collections import defaultdict
from datetime import datetime

import structlog
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.accounts.tables import User, UserStatus
from n2watch.channels.tables import Subscription, SyncRequest, SyncRun, SyncTrigger
from n2watch.core.settings import Settings
from n2watch.discovery.windows import scheduled_window
from n2watch.jobs.service import enqueue_job
from n2watch.jobs.tables import JobStage, ProcessingJob
from n2watch.scheduling.check_times import next_check
from n2watch.scheduling.progress import UNFINISHED_JOB_STATUSES
from n2watch.scheduling.tables import Schedule

logger = structlog.stdlib.get_logger(__name__)

# The advisory lock only one scheduler holds at a time: a constant of our own,
# "N2W" and "SCH" in ASCII, unlikely to be taken by anything else.
SCHEDULER_LOCK_KEY = 0x4E3257_534348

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
    for schedule in due_schedules:
        # Missed checks coalesce: the next one is the first still to come.
        schedule.next_run_at = next_check(
            schedule.check_times,
            schedule.interval_minutes,
            settings.default_timezone,
            tick_start,
        )
    subscriptions = await _subscriptions_to_check(
        session, [schedule.user_id for schedule in due_schedules]
    )
    await _start_runs(session, settings, subscriptions, tick_start)
    if due_schedules:
        logger.info("scheduler tick", due_schedules=len(due_schedules), runs=len(subscriptions))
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
            select(User.id)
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
    # Everyone has the operator's time zone until users choose one (M4 slice 2).
    first_check = next_check(
        settings.schedule_default_times, None, settings.default_timezone, tick_start
    )
    await session.execute(
        insert(Schedule)
        .values(
            [
                {
                    "id": uuid.uuid4(),
                    "user_id": user_id,
                    "check_times": settings.schedule_default_times,
                    "next_run_at": first_check,
                }
                for user_id in users_without_schedule
            ]
        )
        # The user saved one at this very moment: theirs stands.
        .on_conflict_do_nothing(index_elements=[Schedule.user_id])
    )


async def _subscriptions_to_check(
    session: AsyncSession, user_ids: list[uuid.UUID]
) -> list[Subscription]:
    """The users' subscriptions a scheduled check covers.

    Enabled, of an active account, past their first sync (which has the
    watermark to start from), and with no initial or scheduled run still in
    progress: a check never overlaps another of the same subscription
    (FR-05). A skipped subscription loses nothing, because its next check
    starts at the same watermark. A pending run whose job failed is not in
    progress.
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
                Subscription.last_successful_discovery_at.is_not(None),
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
    tick_start: datetime,
) -> None:
    """Write one request per user and one run per subscription, with one discovery job per channel.

    The runs of different users on one channel share its job, so YouTube is
    asked once for all of them (FR-05: coalesce overlapping channel
    discovery); each run keeps its own window and marks its own subscription.
    """
    by_channel: dict[uuid.UUID, list[Subscription]] = defaultdict(list)
    for subscription in subscriptions:
        by_channel[subscription.channel_id].append(subscription)

    requests: dict[uuid.UUID, SyncRequest] = {}
    for channel_id, channel_subscriptions in by_channel.items():
        job_id = await enqueue_job(
            session,
            JobStage.DISCOVERY,
            f"discovery:scheduled:{channel_id}:{tick_start.isoformat()}",
        )
        # The key holds this tick's start, and only one tick runs at a time.
        assert job_id is not None
        for subscription in channel_subscriptions:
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
            assert subscription.last_successful_discovery_at is not None  # chosen for having one
            window, is_shortened = scheduled_window(
                subscription.last_successful_discovery_at,
                tick_start,
                settings.default_timezone,
                settings.sync_max_days,
            )
            session.add(
                SyncRun(
                    request_id=request.id,
                    user_id=subscription.user_id,
                    channel_id=channel_id,
                    subscription_id=subscription.id,
                    job_id=job_id,
                    window_start=window.start,
                    window_end=window.end,
                    window_shortened=is_shortened,
                    started_at=tick_start,
                )
            )
