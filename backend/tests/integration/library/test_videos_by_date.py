"""WI-038: the Videos list narrowed to the publication dates a person chose, in their time zone.

The users here have no time zone of their own, so the operator's default,
Asia/Singapore (UTC+8), applies: a zone ahead of UTC, where a local day starts
at 16:00 UTC the day before.
"""

from datetime import UTC, date, datetime
from http import HTTPStatus
from typing import TypedDict

from nt2w.core.settings import Settings
from tests.integration.library.test_library_access import listed, set_enabled
from tests.integration.library_support import (
    FIRST_SEES,
    FIRSTS_CHANNEL,
    SECONDS_CHANNEL,
    SHARED_CHANNEL,
    SeededVideo,
    TwoUserLibrary,
    add_videos,
)

# The query's dates; "from" is a Python keyword, hence the functional form.
Dates = TypedDict("Dates", {"from": str, "to": str}, total=False)

# 20 to 26 November 2026, in Singapore.
CHOSEN: Dates = {"from": "2026-11-20", "to": "2026-11-26"}
FROM_THE_LAST_DAY: Dates = {"from": "2026-11-26"}

JUST_BEFORE = SeededVideo("justBefore0", FIRSTS_CHANNEL, "ready", "en")
FIRST_MOMENT = SeededVideo("firstMoment", FIRSTS_CHANNEL, "ready", "en")
LAST_MOMENT = SeededVideo("lastMoment0", FIRSTS_CHANNEL, "ready", "en")
JUST_AFTER = SeededVideo("justAfter00", FIRSTS_CHANNEL, "ready", "en")
DATE_ONLY_BEFORE = SeededVideo("dateBefore0", FIRSTS_CHANNEL, "queued", "en")
DATE_ONLY_FIRST = SeededVideo("dateFirst00", FIRSTS_CHANNEL, "queued", "en")
DATE_ONLY_LAST = SeededVideo("dateLast000", FIRSTS_CHANNEL, "queued", "en")
DATE_ONLY_AFTER = SeededVideo("dateAfter00", FIRSTS_CHANNEL, "queued", "en")
SHARED_INSIDE = SeededVideo("sharedInsid", SHARED_CHANNEL, "ready", "en")
SECONDS_INSIDE = SeededVideo("secondInsid", SECONDS_CHANNEL, "ready", "en")


def _add_november(settings: Settings) -> None:
    add_videos(
        settings,
        [
            (JUST_BEFORE, datetime(2026, 11, 19, 15, 59, tzinfo=UTC)),  # 19 Nov, 23:59 local
            (FIRST_MOMENT, datetime(2026, 11, 19, 16, 0, tzinfo=UTC)),  # 20 Nov, 00:00 local
            (LAST_MOMENT, datetime(2026, 11, 26, 15, 59, tzinfo=UTC)),  # 26 Nov, 23:59 local
            (JUST_AFTER, datetime(2026, 11, 26, 16, 0, tzinfo=UTC)),  # 27 Nov, 00:00 local
            # Known only by their dates, which count as given (ADR-0011).
            (DATE_ONLY_BEFORE, date(2026, 11, 19)),
            (DATE_ONLY_FIRST, date(2026, 11, 20)),
            (DATE_ONLY_LAST, date(2026, 11, 26)),
            (DATE_ONLY_AFTER, date(2026, 11, 27)),
            (SHARED_INSIDE, datetime(2026, 11, 22, 4, 0, tzinfo=UTC)),
            (SECONDS_INSIDE, datetime(2026, 11, 22, 5, 0, tzinfo=UTC)),
        ],
    )


def _ids(*videos: SeededVideo) -> list[str]:
    return [video.youtube_video_id for video in videos]


def test_wi038_c1_the_list_holds_the_videos_published_on_the_chosen_dates_in_the_users_zone(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    _add_november(api_settings)
    first = two_user_library.first

    # Newest first; a date-only video is placed at the start of its date in UTC.
    inside = _ids(LAST_MOMENT, DATE_ONLY_LAST, SHARED_INSIDE, DATE_ONLY_FIRST, FIRST_MOMENT)
    assert listed(first, "/videos", **CHOSEN) == inside
    assert listed(first, "/videos", page_size=1, **CHOSEN) == inside
    assert listed(first, "/videos", channel=FIRSTS_CHANNEL, **CHOSEN) == _ids(
        LAST_MOMENT, DATE_ONLY_LAST, DATE_ONLY_FIRST, FIRST_MOMENT
    )


def test_wi038_c1_either_date_alone_limits_one_side(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    _add_november(api_settings)
    first = two_user_library.first

    assert listed(first, "/videos", to="2026-11-20") == _ids(
        DATE_ONLY_FIRST, FIRST_MOMENT, JUST_BEFORE, DATE_ONLY_BEFORE
    )
    # The library's own videos were published within the last hours.
    assert listed(first, "/videos", **FROM_THE_LAST_DAY) == [
        *FIRST_SEES,
        *_ids(DATE_ONLY_AFTER, JUST_AFTER, LAST_MOMENT, DATE_ONLY_LAST),
    ]


def test_wi038_c2_the_dates_never_show_a_video_the_user_may_not_see(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    _add_november(api_settings)
    first, second = two_user_library.first, two_user_library.second

    assert SECONDS_INSIDE.youtube_video_id not in listed(first, "/videos", **CHOSEN)
    assert listed(first, "/videos", channel=SECONDS_CHANNEL, **CHOSEN) == []
    assert listed(second, "/videos", **CHOSEN) == _ids(SECONDS_INSIDE, SHARED_INSIDE)

    set_enabled(first, two_user_library.subscription(first, FIRSTS_CHANNEL), False)

    assert listed(first, "/videos", **CHOSEN) == _ids(SHARED_INSIDE)
    assert listed(first, "/videos", channel=FIRSTS_CHANNEL, **CHOSEN) == []


def test_wi038_c2_dates_in_the_wrong_order_or_outside_the_calendar_are_refused(
    two_user_library: TwoUserLibrary,
) -> None:
    first = two_user_library.first

    wrong_order = first.get("/videos", params={"from": "2026-11-26", "to": "2026-11-20"})
    assert wrong_order.status_code == HTTPStatus.UNPROCESSABLE_CONTENT
    assert wrong_order.json()["detail"] == "The start date is after the end date."
    for params in ({"from": "1900-01-01"}, {"to": "9999-01-01"}, {"from": "20 Nov"}):
        assert first.get("/videos", params=params).status_code == (HTTPStatus.UNPROCESSABLE_CONTENT)
