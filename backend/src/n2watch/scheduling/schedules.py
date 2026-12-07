"""A user's own schedule: reading it, with the operator's default until they save one, and saving it (FR-05).

The schedule is private: every query names the user, and nothing here reads
or changes anyone else's.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, time

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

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
    session: AsyncSession, settings: Settings, user_id: uuid.UUID
) -> UserSchedule:
    async with session.begin():
        schedule = await session.scalar(select(Schedule).where(Schedule.user_id == user_id))
        if schedule is not None:
            return _saved(schedule)
        now = await session.scalar(select(func.now()))
    assert now is not None
    return UserSchedule(
        check_times=settings.schedule_default_times,
        interval_minutes=None,
        enabled=True,
        next_run_at=next_check(
            settings.schedule_default_times, None, settings.default_timezone, now
        ),
        is_default=True,
    )


async def save_schedule(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    check_times: list[time],
    interval_minutes: int | None,
    enabled: bool,
) -> UserSchedule:
    """Save the user's schedule, replacing what was there; its next check counts from now.

    `check_times` and `interval_minutes` are one or the other, checked at the
    boundary; the interval must be at least the operator's minimum.

    Raises:
        IntervalTooShort: below `schedule_min_interval_minutes`.
    """
    if interval_minutes is not None and interval_minutes < settings.schedule_min_interval_minutes:
        raise IntervalTooShort
    async with session.begin():
        now = await session.scalar(select(func.now()))
        assert now is not None
        next_run_at = (
            next_check(check_times, interval_minutes, settings.default_timezone, now)
            if enabled
            else None
        )
        values = {
            "check_times": sorted(check_times),
            "interval_minutes": interval_minutes,
            "enabled": enabled,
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


def _saved(schedule: Schedule) -> UserSchedule:
    return UserSchedule(
        check_times=schedule.check_times,
        interval_minutes=schedule.interval_minutes,
        enabled=schedule.enabled,
        next_run_at=schedule.next_run_at,
        is_default=False,
    )
