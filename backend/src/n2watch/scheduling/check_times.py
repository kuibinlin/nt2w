"""When a schedule's next check falls (FR-05, §17.4). Pure: no database, web or queue.

A schedule either lists times of day, read in the user's time zone, or checks
every so many minutes. Daylight saving: a listed time that a clock change
skips (01:30 in London on the night clocks go forward) is read with the
offset before the change, so it is checked an hour later by the new clock
(02:30); a time that happens twice (01:30 on the night clocks go back) is
checked once, the first time.
"""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo


def next_check(
    check_times: list[time],
    interval_minutes: int | None,
    user_timezone: ZoneInfo,
    after: datetime,
) -> datetime:
    """The first check strictly after `after`, in UTC.

    Missed checks are never replayed one by one: the next check is always the
    first one still to come, so a scheduler that was down for a day checks
    once and then keeps to the times (§17.4: coalesce missed runs).
    """
    if interval_minutes is not None:
        return (after + timedelta(minutes=interval_minutes)).astimezone(UTC)
    local_today = after.astimezone(user_timezone).date()
    # Today's times may all have passed; tomorrow's cannot. Comparing in UTC
    # matters: Python compares two times in the same zone by their wall
    # clocks, ignoring which of a repeated hour each is.
    candidates = (
        datetime.combine(
            local_today + timedelta(days=days_ahead), check_time, user_timezone
        ).astimezone(UTC)
        for days_ahead in (0, 1)
        for check_time in check_times
    )
    return min(candidate for candidate in candidates if candidate > after.astimezone(UTC))
