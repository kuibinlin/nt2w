"""WI-021: each user's own time zone and playback lead-in, and what follows them (FR-01, FR-13, FR-14).

The cross-user and refusal tests (C2, C3) were written before the routes.
Every test drives the real API against a migrated PostgreSQL database.
"""

from datetime import UTC, date, datetime, timedelta
from http import HTTPStatus
from typing import Any
from zoneinfo import ZoneInfo

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from nt2w.core.settings import Settings
from nt2w.discovery.windows import initial_sync_window
from tests.integration.conftest import SignedInUser, TwoUsers
from tests.integration.library_support import FIRSTS, SHARED, TwoUserLibrary

CHANNEL_ID = "UCabcdefghijklmnopqrstuv"
LONDON = ZoneInfo("Europe/London")
LOS_ANGELES = ZoneInfo("America/Los_Angeles")
# A day apart at every moment: UTC+14 and UTC-11.
KIRITIMATI = ZoneInfo("Pacific/Kiritimati")
PAGO_PAGO = ZoneInfo("Pacific/Pago_Pago")


def save(user: SignedInUser, **preferences: Any) -> httpx2.Response:
    return user.request("PUT", "/preferences", json=preferences)


def saved(user: SignedInUser, timezone: str, lead_in_seconds: int = 3) -> dict[str, Any]:
    response = save(user, timezone=timezone, lead_in_seconds=lead_in_seconds)
    assert response.status_code == HTTPStatus.OK, response.text
    body: dict[str, Any] = response.json()
    return body


def run_sql(settings: Settings, statement: str, **values: object) -> list[tuple[object, ...]]:
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        with engine.begin() as connection:
            result = connection.execute(text(statement), values)
            return [tuple(row) for row in result] if result.returns_rows else []
    finally:
        engine.dispose()


# C1: defaults, saving, and /me.


def test_c1_a_new_user_has_the_operators_time_zone_and_a_lead_in_of_three_seconds(
    two_users: TwoUsers,
) -> None:
    preferences = two_users.first.get("/preferences").json()

    assert (preferences["timezone"], preferences["lead_in_seconds"]) == ("Asia/Singapore", 3)
    assert preferences["timezone_is_default"] is True
    assert preferences["max_lead_in_seconds"] == 30
    assert two_users.first.get("/me").json()["timezone"] == "Asia/Singapore"


def test_c1_the_zones_offered_are_current_places_and_utc_sorted(two_users: TwoUsers) -> None:
    offered = two_users.first.get("/preferences").json()["timezones"]

    assert {
        "Asia/Singapore",
        "Asia/Shanghai",
        "Asia/Kolkata",
        "Europe/Kyiv",
        "America/Argentina/Buenos_Aires",
        "UTC",
    } <= set(offered)
    # Old aliases a newer tz database may drop are not offered.
    assert not {"US/Eastern", "Asia/Calcutta", "Asia/Chongqing", "Singapore"} & set(offered)
    assert offered == sorted(offered)


def test_c1_saving_replaces_both_and_every_answer_shows_them(two_users: TwoUsers) -> None:
    first = two_users.first

    answer = saved(first, "Europe/London", 10)

    assert (answer["timezone"], answer["lead_in_seconds"]) == ("Europe/London", 10)
    assert answer["timezone_is_default"] is False
    assert first.get("/preferences").json() == answer
    assert first.get("/me").json()["timezone"] == "Europe/London"
    assert first.get("/schedule").json()["timezone"] == "Europe/London"


@pytest.mark.parametrize("alias", ["US/Eastern", "Asia/Calcutta", "Singapore"])
def test_c2_an_old_alias_is_refused(two_users: TwoUsers, alias: str) -> None:
    # Refused whether this machine's tz database still ships the alias (macOS)
    # or has dropped it (Debian 13, Ubuntu 24.04); tests/unit/test_timezones.py
    # shows that an alias which loads is not offered.
    response = save(two_users.first, timezone=alias, lead_in_seconds=3)

    assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT
    assert [error["field"] for error in response.json()["errors"]] == ["body.timezone"]


# C2: refusals.


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"timezone": "Mars/Olympus_Mons"}, "body.timezone"),
        ({"timezone": ""}, "body.timezone"),
        ({"timezone": "asia/singapore"}, "body.timezone"),
        ({"timezone": "../../../etc/passwd"}, "body.timezone"),
        ({"timezone": "/usr/share/zoneinfo/UTC"}, "body.timezone"),
        ({"timezone": "posixrules"}, "body.timezone"),
        ({"timezone": "Etc/UTC"}, "body.timezone"),  # it loads everywhere, but is not a place
        ({"timezone": "A" * 65}, "body.timezone"),
        ({"timezone": None}, "body.timezone"),
        ({"lead_in_seconds": -1}, "body.lead_in_seconds"),
        ({"lead_in_seconds": 31}, "body.lead_in_seconds"),
        ({"lead_in_seconds": 2.5}, "body.lead_in_seconds"),
        ({"lead_in_seconds": "3"}, "body.lead_in_seconds"),
        ({"lead_in_seconds": True}, "body.lead_in_seconds"),
    ],
)
def test_c2_a_zone_the_server_does_not_know_or_a_lead_in_out_of_bounds_is_refused(
    two_users: TwoUsers, change: dict[str, Any], field: str
) -> None:
    first = two_users.first
    before = first.get("/preferences").json()

    response = save(first, **{"timezone": "Europe/London", "lead_in_seconds": 5, **change})

    assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT, response.text
    assert response.json()["code"] == "validation_failed"
    assert [error["field"] for error in response.json()["errors"]] == [field]
    assert first.get("/preferences").json() == before


def test_c2_both_settings_are_needed(two_users: TwoUsers) -> None:
    for change in ({"timezone": "Europe/London"}, {"lead_in_seconds": 5}, {}):
        response = save(two_users.first, **change)
        assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT, change


# C3: one's own, and nobody else's.


def test_c3_signed_out_nothing_is_read_or_saved(api_client: TestClient) -> None:
    assert api_client.get("/preferences").status_code == HTTPStatus.UNAUTHORIZED
    response = api_client.put(
        "/preferences", json={"timezone": "Europe/London", "lead_in_seconds": 5}
    )
    assert response.status_code == HTTPStatus.UNAUTHORIZED
    assert response.json()["code"] == "not_authenticated"


def test_c3_a_save_sent_from_another_site_is_refused_and_changes_nothing(
    two_users: TwoUsers,
) -> None:
    first = two_users.first

    response = first.request(
        "PUT",
        "/preferences",
        json={"timezone": "Europe/London", "lead_in_seconds": 5},
        headers={"sec-fetch-site": "cross-site"},
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert response.json()["code"] == "cross_site_request"
    assert first.get("/preferences").json()["timezone"] == "Asia/Singapore"


def test_c3_a_user_named_in_the_body_is_ignored_and_only_ones_own_settings_change(
    two_users: TwoUsers,
) -> None:
    first, second = two_users

    response = save(
        first,
        timezone="Europe/London",
        lead_in_seconds=10,
        user_id=str(second.id),
        id=str(second.id),
        username=second.username,
    )

    assert response.status_code == HTTPStatus.OK, response.text
    assert first.get("/preferences").json()["timezone"] == "Europe/London"
    theirs = second.get("/preferences").json()
    assert (theirs["timezone"], theirs["lead_in_seconds"]) == ("Asia/Singapore", 3)
    assert second.get("/me").json()["timezone"] == "Asia/Singapore"


def test_c3_one_users_choices_never_reach_another(two_users: TwoUsers) -> None:
    first, second = two_users
    saved(first, "America/Los_Angeles", 0)

    assert second.get("/preferences").json()["timezone"] == "Asia/Singapore"
    assert second.get("/schedule").json()["timezone"] == "Asia/Singapore"


# AC-16, AC-17: the lead-in in every link.


def places(user: SignedInUser, query: str) -> dict[str, list[str]]:
    """The playback links of a search, by video."""
    results = user.get("/search", params={"q": query}).json()["videos"]
    return {
        video["youtube_video_id"]: [place["playback_url"] for place in video["places"]]
        for video in results
    }


def first_segment_link(user: SignedInUser, youtube_video_id: str) -> str:
    transcript = user.get(f"/videos/{youtube_video_id}/transcript").json()
    link: str = transcript["segments"][0]["playback_url"]
    return link


def test_ac16_links_start_at_151_seconds_with_the_default_lead_in_and_follow_a_saved_one(
    two_user_library: TwoUserLibrary,
) -> None:
    first, second = two_user_library.first, two_user_library.second
    watch = f"https://www.youtube.com/watch?v={SHARED.youtube_video_id}"
    assert first_segment_link(first, SHARED.youtube_video_id) == f"{watch}&t=151s"
    assert places(first, "invested")[SHARED.youtube_video_id] == [f"{watch}&t=151s"]

    saved(first, "Asia/Singapore", 10)

    assert first_segment_link(first, SHARED.youtube_video_id) == f"{watch}&t=144s"
    assert places(first, "invested")[SHARED.youtube_video_id] == [f"{watch}&t=144s"]
    # The second user's links keep their own lead-in.
    assert first_segment_link(second, SHARED.youtube_video_id) == f"{watch}&t=151s"


@pytest.mark.parametrize("lead_in_seconds", [0, 3, 30])
def test_ac17_a_match_at_two_seconds_links_to_zero_whatever_the_lead_in(
    two_user_library: TwoUserLibrary, lead_in_seconds: int
) -> None:
    first = two_user_library.first
    saved(first, "Asia/Singapore", lead_in_seconds)
    expected = 2 if lead_in_seconds == 0 else 0
    link = f"https://www.youtube.com/watch?v={FIRSTS.youtube_video_id}&t={expected}s"

    assert first_segment_link(first, FIRSTS.youtube_video_id) == link
    assert places(first, "新加坡")[FIRSTS.youtube_video_id] == [link]


# C4 to C6: windows, schedules and dates in the user's zone.


def test_c4_a_first_sync_covers_the_users_own_three_local_dates(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    saved(first, "America/Los_Angeles")

    response = first.post("/subscriptions", json={"channel": CHANNEL_ID})

    assert response.status_code == HTTPStatus.CREATED, response.text
    [(window_start, window_end)] = run_sql(
        api_settings, "SELECT window_start, window_end FROM sync_history"
    )
    assert isinstance(window_start, datetime) and isinstance(window_end, datetime)
    assert window_start == initial_sync_window(window_end, LOS_ANGELES).start
    assert window_start.astimezone(LOS_ANGELES).time().hour == 0
    assert window_start != initial_sync_window(window_end, ZoneInfo("Asia/Singapore")).start


def test_c5_a_new_zone_moves_the_next_daily_check_to_the_same_local_time_there(
    two_users: TwoUsers,
) -> None:
    first = two_users.first
    first.request("PUT", "/schedule", json={"enabled": True, "check_times": ["07:15"]})

    saved(first, "Europe/London")

    schedule = first.get("/schedule").json()
    next_check = datetime.fromisoformat(schedule["next_check_at"])
    local = next_check.astimezone(LONDON)
    assert (local.hour, local.minute, schedule["timezone"]) == (7, 15, "Europe/London")
    assert timedelta(0) < next_check - datetime.now(UTC) <= timedelta(days=1)


def test_c5_an_interval_or_a_paused_schedule_keeps_its_next_check(two_users: TwoUsers) -> None:
    first, second = two_users
    every_hour = first.request(
        "PUT", "/schedule", json={"enabled": True, "interval_minutes": 60}
    ).json()
    paused = second.request(
        "PUT", "/schedule", json={"enabled": False, "check_times": ["07:15"]}
    ).json()

    saved(first, "Europe/London")
    saved(second, "Europe/London")

    assert first.get("/schedule").json()["next_check_at"] == every_hour["next_check_at"]
    assert second.get("/schedule").json()["next_check_at"] == paused["next_check_at"] is None


def test_c5_a_new_zone_never_checks_within_the_minimum_interval_of_the_last_check(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    soon_in_london = (datetime.now(LONDON) + timedelta(minutes=2)).strftime("%H:%M")
    first.request("PUT", "/schedule", json={"enabled": True, "check_times": [soon_in_london]})
    run_sql(
        api_settings,
        "INSERT INTO sync_requests (id, user_id, trigger_type, created_at)"
        " VALUES (gen_random_uuid(), :user_id, 'scheduled', now())",
        user_id=first.id,
    )

    saved(first, "Europe/London")

    next_check = datetime.fromisoformat(first.get("/schedule").json()["next_check_at"])
    # Not in two minutes, which the minimum of five forbids: the same time tomorrow.
    assert next_check - datetime.now(UTC) > timedelta(hours=23)


def test_c6_a_check_asked_for_by_date_covers_the_users_own_local_date(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    assert first.post("/subscriptions", json={"channel": CHANNEL_ID}).status_code == 201
    saved(first, "Pacific/Kiritimati")
    yesterday = datetime.now(KIRITIMATI).date() - timedelta(days=1)

    response = first.post(
        "/sync-requests",
        json={"from_date": yesterday.isoformat(), "to_date": yesterday.isoformat()},
    )

    assert response.status_code == HTTPStatus.ACCEPTED, response.text
    [(window_start, window_end)] = run_sql(
        api_settings,
        "SELECT r.window_start, r.window_end FROM sync_history r"
        " JOIN sync_requests q ON q.id = r.request_id WHERE q.trigger_type = 'manual'",
    )
    midnight = datetime.combine(yesterday, datetime.min.time(), KIRITIMATI)
    assert (window_start, window_end) == (midnight, midnight + timedelta(days=1))


def test_c6_search_dates_are_the_users_own_local_dates(
    two_user_library: TwoUserLibrary,
) -> None:
    first = two_user_library.first
    published_at = two_user_library.published_at[SHARED.youtube_video_id]

    def found_on(day: date) -> bool:
        results = first.get(
            "/search", params={"q": "invested", "from": day.isoformat(), "to": day.isoformat()}
        ).json()["videos"]
        return SHARED.youtube_video_id in [video["youtube_video_id"] for video in results]

    saved(first, "Pacific/Kiritimati")
    date_in_kiritimati = published_at.astimezone(KIRITIMATI).date()
    assert found_on(date_in_kiritimati)

    saved(first, "Pacific/Pago_Pago")
    assert not found_on(date_in_kiritimati)
    assert found_on(published_at.astimezone(PAGO_PAGO).date())


def test_c4_resuming_a_channel_that_never_synced_covers_the_users_own_three_local_dates(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    subscription = first.post("/subscriptions", json={"channel": CHANNEL_ID}).json()
    first.patch(f"/subscriptions/{subscription['id']}", json={"enabled": False})
    # The first sync failed, so resuming starts it again.
    run_sql(api_settings, "UPDATE processing_jobs SET status = 'failed'")
    saved(first, "America/Los_Angeles")

    response = first.patch(f"/subscriptions/{subscription['id']}", json={"enabled": True})

    assert response.status_code == HTTPStatus.OK, response.text
    [(window_start, window_end)] = run_sql(
        api_settings,
        "SELECT window_start, window_end FROM sync_history ORDER BY started_at DESC LIMIT 1",
    )
    assert isinstance(window_start, datetime) and isinstance(window_end, datetime)
    assert window_start == initial_sync_window(window_end, LOS_ANGELES).start


def test_c5_a_schedule_never_saved_checks_at_the_standard_times_in_the_users_zone(
    two_users: TwoUsers,
) -> None:
    first = two_users.first
    saved(first, "Europe/London")

    schedule = first.get("/schedule").json()

    local = datetime.fromisoformat(schedule["next_check_at"]).astimezone(LONDON)
    assert (local.hour, local.minute) in ((8, 0), (12, 0), (20, 0))
    assert (schedule["is_default"], schedule["timezone_is_default"]) == (True, False)


def test_c5_a_saved_schedule_checks_at_its_times_in_the_users_zone(two_users: TwoUsers) -> None:
    first = two_users.first
    saved(first, "Europe/London")

    schedule = first.request(
        "PUT", "/schedule", json={"enabled": True, "check_times": ["07:15"]}
    ).json()

    local = datetime.fromisoformat(schedule["next_check_at"]).astimezone(LONDON)
    assert (local.hour, local.minute, schedule["timezone"]) == (7, 15, "Europe/London")


# A stored zone that no longer loads (the server's tz database changed).


def test_a_stored_zone_that_no_longer_loads_reads_as_the_default_and_can_be_replaced(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    run_sql(
        api_settings,
        "UPDATE users SET timezone = 'Gone/Nowhere' WHERE id = :user_id",
        user_id=first.id,
    )

    assert first.get("/me").json()["timezone"] == "Asia/Singapore"
    assert first.get("/preferences").json()["timezone"] == "Asia/Singapore"
    assert first.get("/schedule").json()["timezone"] == "Asia/Singapore"
    assert saved(first, "Europe/London")["timezone"] == "Europe/London"
