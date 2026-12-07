"""WI-015 AC-02 and C3: the initial sync window, and the exact and date-only rules of ADR-0011; WI-019: scheduled and manual windows."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from n2watch.discovery.windows import (
    Publication,
    SyncWindow,
    dates_window,
    initial_sync_window,
    may_be_in_window,
    scheduled_window,
)

SINGAPORE = ZoneInfo("Asia/Singapore")

# The specification's example: a first sync starting 7 Dec 2026 at 20:46 SGT.
RUN_START = datetime(2026, 12, 7, 20, 46, tzinfo=SINGAPORE)
WINDOW = SyncWindow(
    start=datetime(2026, 12, 4, 16, 0, tzinfo=UTC), end=datetime(2026, 12, 7, 12, 46, tzinfo=UTC)
)


def test_ac02_the_initial_window_is_three_local_dates_ending_at_run_start() -> None:
    window = initial_sync_window(RUN_START, SINGAPORE)

    assert window == WINDOW
    assert window.start.tzinfo is UTC and window.end.tzinfo is UTC


def test_ac02_a_run_just_after_local_midnight_still_covers_three_dates() -> None:
    run_start = datetime(2026, 12, 7, 0, 0, 1, tzinfo=SINGAPORE)

    window = initial_sync_window(run_start, SINGAPORE)

    assert window.start == datetime(2026, 12, 5, 0, 0, tzinfo=SINGAPORE)
    assert window.end == run_start


def test_ac02_the_window_follows_the_users_time_zone_not_utc() -> None:
    run_start = datetime(2026, 12, 7, 12, 46, tzinfo=UTC)

    window = initial_sync_window(run_start, ZoneInfo("America/Los_Angeles"))

    # 04:46 on 7 Dec in Los Angeles: the window starts at 00:00 PST on 5 Dec.
    assert window.start == datetime(2026, 12, 5, 8, 0, tzinfo=UTC)


def test_ac02_a_daylight_saving_change_inside_the_window_keeps_local_midnight() -> None:
    # Europe/London moves its clocks back on 25 Oct 2026.
    run_start = datetime(2026, 10, 26, 9, 0, tzinfo=UTC)

    window = initial_sync_window(run_start, ZoneInfo("Europe/London"))

    assert window.start == datetime(2026, 10, 23, 23, 0, tzinfo=UTC)  # 00:00 BST on 24 Oct
    # 24 hours on 24 Oct, 25 on 25 Oct (the clocks go back) and 9 on 26 Oct.
    assert window.end - window.start == timedelta(hours=24 + 25 + 9)


def test_ac02_a_date_whose_midnight_is_skipped_starts_when_the_date_begins() -> None:
    # Havana moves its clocks from 00:00 to 01:00 on 8 March 2026: midnight never happens.
    havana = ZoneInfo("America/Havana")
    run_start = datetime(2026, 3, 10, 12, 0, tzinfo=havana)

    window = initial_sync_window(run_start, havana)

    assert window.start == datetime(
        2026, 3, 8, 5, 0, tzinfo=UTC
    )  # 01:00 CDT, the date's first moment
    assert window.start.astimezone(havana).date() == date(2026, 3, 8)


@pytest.mark.parametrize(
    ("published_at", "inside"),
    [
        (WINDOW.start - timedelta(microseconds=1), False),  # older
        (WINDOW.start, True),  # start inclusive
        (WINDOW.end - timedelta(microseconds=1), True),
        (WINDOW.end, False),  # end exclusive: after run start
    ],
)
def test_ac02_an_exact_publication_is_inside_from_start_inclusive_to_end_exclusive(
    published_at: datetime, inside: bool
) -> None:
    assert may_be_in_window(Publication.exact(published_at), WINDOW) is inside


def test_an_exact_publication_records_its_utc_date() -> None:
    publication = Publication.exact(datetime(2026, 12, 5, 0, 30, tzinfo=SINGAPORE))

    assert publication.publication_date == date(2026, 12, 4)
    assert publication.published_at == datetime(2026, 12, 4, 16, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    ("publication_date", "inside"),
    [
        # 3 Dec ends, at UTC−12, at 4 Dec 12:00Z: before the window's start (4 Dec 16:00Z).
        (date(2026, 12, 3), False),
        # 4 Dec may be the window's first hours, in Singapore or anywhere ahead of it.
        (date(2026, 12, 4), True),
        (date(2026, 12, 7), True),
        # 8 Dec begins, at UTC+14, at 7 Dec 10:00Z: before the window's end (12:46Z).
        (date(2026, 12, 8), True),
        # 9 Dec begins, at UTC+14, at 8 Dec 10:00Z: after run start.
        (date(2026, 12, 9), False),
    ],
)
def test_c3_a_date_only_publication_is_inside_when_its_date_anywhere_touches_the_window(
    publication_date: date, inside: bool
) -> None:
    publication = Publication.date_only(publication_date)

    assert publication.published_at is None  # no time is made up
    assert may_be_in_window(publication, WINDOW) is inside


# WI-019: scheduled and manual windows.

SCHEDULED_RUN_START = datetime(2026, 12, 7, 12, 0, tzinfo=SINGAPORE)


def test_wi019_c3_a_scheduled_window_looks_back_three_local_dates_when_the_watermark_is_recent() -> (
    None
):
    watermark = datetime(2026, 12, 7, 8, 0, tzinfo=SINGAPORE)

    window, is_shortened = scheduled_window(watermark, SCHEDULED_RUN_START, SINGAPORE, 31)

    assert window == SyncWindow(
        start=datetime(2026, 12, 5, 0, 0, tzinfo=SINGAPORE), end=SCHEDULED_RUN_START
    )
    assert not is_shortened


def test_ac05_a_scheduled_window_after_an_outage_starts_at_the_watermark() -> None:
    watermark = datetime(2026, 11, 30, 20, 0, tzinfo=SINGAPORE)

    window, is_shortened = scheduled_window(watermark, SCHEDULED_RUN_START, SINGAPORE, 31)

    assert window == SyncWindow(start=watermark, end=SCHEDULED_RUN_START)
    assert window.start.tzinfo is UTC
    assert not is_shortened


def test_wi019_c3_an_outage_longer_than_the_limit_is_shortened_and_says_so() -> None:
    watermark = datetime(2026, 10, 1, tzinfo=SINGAPORE)

    window, is_shortened = scheduled_window(watermark, SCHEDULED_RUN_START, SINGAPORE, 31)

    assert window == SyncWindow(
        start=SCHEDULED_RUN_START - timedelta(days=31), end=SCHEDULED_RUN_START
    )
    assert is_shortened


def test_ac04_a_past_date_ends_at_the_next_local_midnight() -> None:
    window = dates_window(date(2026, 12, 5), date(2026, 12, 5), SINGAPORE, SCHEDULED_RUN_START)

    assert window == SyncWindow(
        start=datetime(2026, 12, 4, 16, 0, tzinfo=UTC),
        end=datetime(2026, 12, 5, 16, 0, tzinfo=UTC),
    )


def test_wi019_c6_a_range_that_includes_today_ends_at_the_request() -> None:
    window = dates_window(date(2026, 12, 5), date(2026, 12, 7), SINGAPORE, SCHEDULED_RUN_START)

    assert window == SyncWindow(
        start=datetime(2026, 12, 5, 0, 0, tzinfo=SINGAPORE), end=SCHEDULED_RUN_START
    )
    assert window.end.tzinfo is UTC
