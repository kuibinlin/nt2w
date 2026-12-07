"""A user's own schedule: reading it, with the operator's default until they save one, and saving it (FR-05).

Check times are read in the user's time zone; when the user changes their
zone, `follow_new_timezone` moves the next check to match.

The schedule is private: every query names the user, and nothing here reads
or changes anyone else's.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.channels.tables import SyncRequest, SyncTrigger
from n2watch.core.settings import Settings
from n2watch.scheduling.check_times import next_check
from n2watch.scheduling.tables import Schedule


class IntervalTooShort(Exception):
    """The interval is shorter than the operator allows."""


@dataclass(frozen=True)
class UserSchedule:
    check_times: list[time]
    interval_minutes: int | None
    enabled: bool
    next_run_at: datetime | None
    is_default: bool
    """The user has not saved a schedule: the operator's default applies."""


async def get_schedule(
    session: AsyncSession, settings: Settings, user_id: uuid.UUID, user_timezone: ZoneInfo
) -> UserSchedule:
    async with session.begin():
        schedule = await session.scalar(select(Schedule).where(Schedule.user_id == user_id))
        if schedule is not None and not schedule.is_default:
            return _saved(schedule)
        now = await session.scalar(select(func.now()))
    assert now is not None
    return UserSchedule(
        check_times=settings.schedule_default_times,
        interval_minutes=None,
        enabled=True,
        next_run_at=next_check(settings.schedule_default_times, None, user_timezone, now),
        is_default=True,
    )


async def save_schedule(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    user_timezone: ZoneInfo,
    check_times: list[time],
    interval_minutes: int | None,
    enabled: bool,
) -> UserSchedule:
    """Save the user's schedule, replacing what was there; its next check counts from now.

    `check_times` and `interval_minutes` are one or the other, checked at the
    boundary; the interval must be at least the operator's minimum. The next
    check also comes at least that minimum after the last scheduled check, so
    that saving again and again cannot check more often than the operator
    allows.

    Raises:
        IntervalTooShort: below `schedule_min_interval_minutes`.
    """
    if interval_minutes is not None and interval_minutes < settings.schedule_min_interval_minutes:
        raise IntervalTooShort
    async with session.begin():
        now = await session.scalar(select(func.now()))
        assert now is not None
        next_run_at = (
            await _next_check_after_save(
                session, settings, user_id, user_timezone, check_times, interval_minutes, now
            )
            if enabled
            else None
        )
        values = {
            "check_times": sorted(check_times),
            "interval_minutes": interval_minutes,
            "enabled": enabled,
            "is_default": False,
            "next_run_at": next_run_at,
            "updated_at": now,
        }
        saved = await session.scalar(
            insert(Schedule)
            .values(id=uuid.uuid4(), user_id=user_id, **values)
            .on_conflict_do_update(index_elements=[Schedule.user_id], set_=values)
            .returning(Schedule)
        )
        assert saved is not None
        return _saved(saved)


async def follow_new_timezone(
    session: AsyncSession, settings: Settings, user_id: uuid.UUID, user_timezone: ZoneInfo
) -> None:
    """Move the user's next daily check to the next of their times in their new zone.

    An interval counts from the last check, whatever the zone, and a paused
    schedule has no next check: both stay as they are. Works in the caller's
    transaction, after the user's zone was changed in it. A schedule saved
    at the same moment with the old zone can keep one next check in it; the
    scheduler reads the new zone for every check after that.
    """
    schedule = await session.scalar(
        select(Schedule).where(Schedule.user_id == user_id).with_for_update()
    )
    if schedule is None or not schedule.enabled or schedule.interval_minutes is not None:
        return
    now = await session.scalar(select(func.now()))
    assert now is not None
    if schedule.next_run_at is None or schedule.next_run_at <= now:
        return  # due: the scheduler checks now and reads the new zone for the next one
    schedule.next_run_at = await _next_check_after_save(
        session, settings, user_id, user_timezone, schedule.check_times, None, now
    )


async def _next_check_after_save(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    user_timezone: ZoneInfo,
    check_times: list[time],
    interval_minutes: int | None,
    now: datetime,
) -> datetime:
    """The first check after now, but not within the minimum interval of the last scheduled one."""
    next_run_at = next_check(check_times, interval_minutes, user_timezone, now)
    last_check = await session.scalar(
        select(func.max(SyncRequest.created_at)).where(
            SyncRequest.user_id == user_id,
            SyncRequest.trigger_type == SyncTrigger.SCHEDULED,
        )
    )
    if last_check is None:
        return next_run_at
    earliest = last_check + timedelta(minutes=settings.schedule_min_interval_minutes)
    if next_run_at >= earliest:
        return next_run_at
    return next_check(check_times, interval_minutes, user_timezone, earliest)


def _saved(schedule: Schedule) -> UserSchedule:
    return UserSchedule(
        check_times=schedule.check_times,
        interval_minutes=schedule.interval_minutes,
        enabled=schedule.enabled,
        next_run_at=schedule.next_run_at,
        is_default=False,
    )
