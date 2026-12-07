"""WI-019 C2: when a schedule's next check falls, in the user's time zone, across clock changes."""

from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

from n2watch.scheduling.check_times import next_check

SINGAPORE = ZoneInfo("Asia/Singapore")
LONDON = ZoneInfo("Europe/London")
DEFAULT_TIMES = [time(8), time(12), time(20)]


def test_c2_the_next_listed_time_today_in_the_users_zone() -> None:
    after = datetime(2026, 12, 7, 9, 30, tzinfo=SINGAPORE)

    assert next_check(DEFAULT_TIMES, None, SINGAPORE, after) == datetime(
        2026, 12, 7, 4, 0, tzinfo=UTC
    )


def test_c2_after_the_last_time_of_the_day_the_first_time_tomorrow() -> None:
    after = datetime(2026, 12, 7, 20, 0, tzinfo=SINGAPORE)  # exactly at the last: strictly after

    assert next_check(DEFAULT_TIMES, None, SINGAPORE, after) == datetime(
        2026, 12, 8, 8, 0, tzinfo=SINGAPORE
    )


def test_c2_missed_checks_are_not_replayed_the_next_is_the_first_still_to_come() -> None:
    """A scheduler down for three days checks once, then keeps to the times (§17.4)."""
    days_later = datetime(2026, 12, 10, 13, 5, tzinfo=SINGAPORE)

    assert next_check(DEFAULT_TIMES, None, SINGAPORE, days_later) == datetime(
        2026, 12, 10, 20, 0, tzinfo=SINGAPORE
    )


def test_c2_an_interval_counts_from_the_check() -> None:
    after = datetime(2026, 12, 7, 23, 50, tzinfo=UTC)

    assert next_check([], 30, SINGAPORE, after) == datetime(2026, 12, 8, 0, 20, tzinfo=UTC)


def test_c2_a_time_the_clocks_skip_is_checked_with_the_offset_before_the_change() -> None:
    """London, 29 Mar 2026: 01:00 GMT becomes 02:00 BST, so 01:30 never shows on the clock."""
    after = datetime(2026, 3, 29, 0, 0, tzinfo=UTC)

    checked = next_check([time(1, 30)], None, LONDON, after)

    assert checked == datetime(2026, 3, 29, 1, 30, tzinfo=UTC)  # 02:30 BST


def test_c2_a_time_the_clocks_repeat_is_checked_once_the_first_time() -> None:
    """London, 25 Oct 2026: 02:00 BST becomes 01:00 GMT, so 01:30 happens twice."""
    first = next_check([time(1, 30)], None, LONDON, datetime(2026, 10, 25, 0, 0, tzinfo=UTC))
    after_first = next_check([time(1, 30)], None, LONDON, first)

    assert first == datetime(2026, 10, 25, 0, 30, tzinfo=UTC)  # 01:30 BST
    assert after_first == datetime(2026, 10, 26, 1, 30, tzinfo=UTC)  # the next day, GMT


def test_c2_times_are_compared_in_real_time_not_by_wall_clock() -> None:
    """The second 01:30 is after the first, though the wall clocks read the same."""
    during_the_repeat = datetime(2026, 10, 25, 1, 0, tzinfo=UTC)  # 01:00 GMT, after 01:30 BST

    assert next_check([time(1, 30), time(9)], None, LONDON, during_the_repeat) == datetime(
        2026, 10, 25, 9, 0, tzinfo=UTC
    )


def test_wi021_c5_a_daily_time_holds_in_local_time_across_the_clock_change() -> None:
    """Los Angeles, 8 Mar 2026: PST becomes PDT, so 08:00 moves from 16:00 to 15:00 UTC."""
    los_angeles = ZoneInfo("America/Los_Angeles")
    before = next_check([time(8)], None, los_angeles, datetime(2026, 3, 7, 0, 0, tzinfo=UTC))
    after = next_check([time(8)], None, los_angeles, before)

    assert before == datetime(2026, 3, 7, 16, 0, tzinfo=UTC)
    assert after == datetime(2026, 3, 8, 15, 0, tzinfo=UTC)
