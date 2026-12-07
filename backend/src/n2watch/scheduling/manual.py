"""Checks a user asks for by hand: today, yesterday, a past date or a range, for one channel or all (FR-06).

The request returns as soon as its runs and their discovery jobs are
written; discovery runs in the worker. The selected local dates become a
window in UTC: a past date ends at the next local midnight, today at the
moment of the request. Only the user's own subscriptions can be named, and
one that is not theirs is not found, exactly as a missing one.
"""

import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.channels.tables import Subscription, SyncRequest, SyncRun, SyncTrigger
from n2watch.core.settings import Settings
from n2watch.discovery.windows import dates_window
from n2watch.jobs.service import enqueue_job
from n2watch.jobs.tables import JobStage, ProcessingJob
from n2watch.scheduling.progress import UNFINISHED_JOB_STATUSES

# The namespace of the per-user advisory lock (two 32-bit keys: this, and a
# hash of the user's ID): one manual request at a time per user, so that two
# identical requests sent at once make one, and the hourly count holds.
MANUAL_SYNC_LOCK_NAMESPACE = 0x4E324D53  # "N2MS" in ASCII

LIMIT_PERIOD = timedelta(hours=1)
# No video on YouTube is older than this; earlier dates are refused, not walked.
EARLIEST_DATE = date(2005, 1, 1)


class DatesRefused(Exception):
    """The dates cannot be checked; the message says why, for the person who chose them."""

    def __init__(self, field: str, reason: str) -> None:
        super().__init__(reason)
        self.field = field


class SubscriptionNotFound(Exception):
    """The user has no subscription with that ID: missing, or someone else's."""


class SubscriptionPaused(Exception):
    """The subscription named is paused: it is not checked until it is resumed."""


class NothingToCheck(Exception):
    """The user follows no channel that is switched on."""


class TooManyManualSyncs(Exception):
    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(f"try again in {retry_after_seconds} seconds")
        self.retry_after_seconds = retry_after_seconds


async def request_manual_sync(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    user_timezone: ZoneInfo,
    from_date: date,
    to_date: date,
    subscription_id: uuid.UUID | None,
) -> tuple[uuid.UUID, bool]:
    """Start a check of the dates, for the one subscription named or all the user's enabled ones.

    The dates are local dates in `user_timezone`.

    Returns the request's ID, and whether it is new: asking again for the
    same dates and channels while that request is unfinished returns it
    instead of starting another.

    Raises:
        DatesRefused: a date in the future, a range that ends before it
            starts, or one longer than `sync_max_days`.
        SubscriptionNotFound, SubscriptionPaused, NothingToCheck: see each.
        TooManyManualSyncs: the user asked `manual_syncs_per_hour` times in
            the last hour.
    """
    async with session.begin():
        await session.execute(
            select(
                func.pg_advisory_xact_lock(MANUAL_SYNC_LOCK_NAMESPACE, func.hashtext(str(user_id)))
            )
        )
        now = await session.scalar(select(func.now()))
        assert now is not None
        _check_dates(from_date, to_date, now.astimezone(user_timezone).date(), settings)
        window = dates_window(from_date, to_date, user_timezone, now)
        if window.start >= window.end:
            # Asked at the very first instant of today, for today.
            raise DatesRefused("to_date", "Nothing can have been published on that date yet.")
        subscriptions = await _subscriptions(session, user_id, subscription_id)

        unfinished = await _unfinished_request(session, user_id, from_date, to_date, subscriptions)
        if unfinished is not None:
            return unfinished, False
        await _check_hourly_limit(session, settings, user_id, now)

        request = SyncRequest(
            id=uuid.uuid4(),
            user_id=user_id,
            trigger_type=SyncTrigger.MANUAL,
            created_at=now,
            from_date=from_date,
            to_date=to_date,
            subscription_id=subscription_id,
        )
        session.add(request)
        for subscription in subscriptions:
            run_id = uuid.uuid4()
            job_id = await enqueue_job(session, JobStage.DISCOVERY, f"discovery:manual:{run_id}")
            assert job_id is not None  # the key holds a new ID
            session.add(
                SyncRun(
                    id=run_id,
                    request_id=request.id,
                    user_id=user_id,
                    channel_id=subscription.channel_id,
                    subscription_id=subscription.id,
                    job_id=job_id,
                    window_start=window.start,
                    window_end=window.end,
                    started_at=now,
                )
            )
        return request.id, True


def _check_dates(from_date: date, to_date: date, local_today: date, settings: Settings) -> None:
    if to_date > local_today or from_date > local_today:
        raise DatesRefused(
            "to_date" if to_date > local_today else "from_date",
            "That date is still to come: only videos already published can be found.",
        )
    if from_date < EARLIEST_DATE:
        raise DatesRefused(
            "from_date", "YouTube has no videos from before 2005: choose a later date."
        )
    if from_date > to_date:
        raise DatesRefused("to_date", "The last date comes before the first. Swap them.")
    if (to_date - from_date).days + 1 > settings.sync_max_days:
        raise DatesRefused(
            "from_date",
            f"Choose at most {settings.sync_max_days} days at a time.",
        )


async def _subscriptions(
    session: AsyncSession, user_id: uuid.UUID, subscription_id: uuid.UUID | None
) -> list[Subscription]:
    if subscription_id is not None:
        subscription = await session.scalar(
            select(Subscription).where(
                Subscription.id == subscription_id, Subscription.user_id == user_id
            )
        )
        if subscription is None:
            raise SubscriptionNotFound
        if not subscription.enabled:
            raise SubscriptionPaused
        return [subscription]
    subscriptions = list(
        await session.scalars(
            select(Subscription).where(Subscription.user_id == user_id, Subscription.enabled)
        )
    )
    if not subscriptions:
        raise NothingToCheck
    return subscriptions


async def _unfinished_request(
    session: AsyncSession,
    user_id: uuid.UUID,
    from_date: date,
    to_date: date,
    subscriptions: list[Subscription],
) -> uuid.UUID | None:
    """The user's manual request for the same dates and the same channels that still has a run to finish.

    The channels are compared run by run, not by the request's own record:
    "all channels" may have grown since, and a request for one channel that
    was removed since no longer names it.
    """
    has_unfinished_run = (
        select(SyncRun.id)
        .join(ProcessingJob, ProcessingJob.id == SyncRun.job_id)
        .where(
            SyncRun.request_id == SyncRequest.id,
            ProcessingJob.status.in_(UNFINISHED_JOB_STATUSES),
        )
        .exists()
    )
    candidates = list(
        await session.scalars(
            select(SyncRequest.id).where(
                SyncRequest.user_id == user_id,
                SyncRequest.trigger_type == SyncTrigger.MANUAL,
                SyncRequest.from_date == from_date,
                SyncRequest.to_date == to_date,
                has_unfinished_run,
            )
        )
    )
    wanted = {subscription.id for subscription in subscriptions}
    for request_id in candidates:
        covered = set(
            await session.scalars(
                select(SyncRun.subscription_id).where(SyncRun.request_id == request_id)
            )
        )
        if covered == wanted:
            return request_id
    return None


async def _check_hourly_limit(
    session: AsyncSession, settings: Settings, user_id: uuid.UUID, now: datetime
) -> None:
    recent = list(
        await session.scalars(
            select(SyncRequest.created_at)
            .where(
                SyncRequest.user_id == user_id,
                SyncRequest.trigger_type == SyncTrigger.MANUAL,
                SyncRequest.created_at > now - LIMIT_PERIOD,
            )
            .order_by(SyncRequest.created_at)
        )
    )
    if len(recent) >= settings.manual_syncs_per_hour:
        # Free again once the oldest of them is an hour old.
        oldest_counted = recent[-settings.manual_syncs_per_hour]
        wait = oldest_counted + LIMIT_PERIOD - now
        raise TooManyManualSyncs(max(1, int(wait.total_seconds()) + 1))
