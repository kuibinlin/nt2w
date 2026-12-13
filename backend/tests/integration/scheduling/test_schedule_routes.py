"""WI-019 C8, C10: each user's own schedule: the default until saved, what may be saved, and nobody else's."""

from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Any
from zoneinfo import ZoneInfo

import httpx2
from fastapi.testclient import TestClient

from nt2w.core.settings import Settings
from nt2w.main import create_app
from tests.integration.conftest import FakeChannelResolver, SignedInUser, TwoUsers


def save(user: SignedInUser, **schedule: Any) -> httpx2.Response:
    return user.request("PUT", "/schedule", json={"enabled": True, **schedule})


def test_c10_a_user_who_never_saved_a_schedule_has_the_operators_default(
    two_users: TwoUsers,
) -> None:
    schedule = two_users.first.get("/schedule").json()

    assert schedule["check_times"] == ["08:00:00", "12:00:00", "20:00:00"]
    assert (schedule["interval_minutes"], schedule["enabled"], schedule["is_default"]) == (
        None,
        True,
        True,
    )
    assert (schedule["timezone"], schedule["min_interval_minutes"]) == ("Asia/Singapore", 5)
    next_check_at = datetime.fromisoformat(schedule["next_check_at"])
    assert timedelta(0) < next_check_at - datetime.now(next_check_at.tzinfo) <= timedelta(hours=12)


def test_c10_check_times_are_saved_in_order_with_their_next_check(two_users: TwoUsers) -> None:
    first = two_users.first

    saved = save(first, check_times=["21:15", "06:30"])

    assert saved.status_code == HTTPStatus.OK, saved.text
    assert saved.json()["check_times"] == ["06:30:00", "21:15:00"]
    assert saved.json()["is_default"] is False
    assert first.get("/schedule").json() == saved.json()
    next_local = datetime.fromisoformat(saved.json()["next_check_at"]).astimezone(
        ZoneInfo("Asia/Singapore")
    )
    assert (next_local.hour, next_local.minute) in ((6, 30), (21, 15))


def test_c10_an_interval_replaces_the_times_and_pausing_leaves_no_next_check(
    two_users: TwoUsers,
) -> None:
    first = two_users.first

    interval = save(first, interval_minutes=30).json()
    paused = save(first, interval_minutes=30, enabled=False).json()

    assert (interval["check_times"], interval["interval_minutes"]) == ([], 30)
    assert interval["next_check_at"] is not None
    assert (paused["enabled"], paused["interval_minutes"], paused["next_check_at"]) == (
        False,
        30,
        None,
    )


def test_c10_a_schedule_that_makes_no_sense_is_refused_and_nothing_is_saved(
    two_users: TwoUsers,
) -> None:
    first = two_users.first
    every_hour = [f"{hour:02d}:00" for hour in range(24)]

    for schedule, field in (
        ({"interval_minutes": 2}, "body.interval_minutes"),
        ({"check_times": ["08:00"], "interval_minutes": 60}, "body"),
        ({}, "body"),
        ({"check_times": ["08:00", "08:00"]}, "body.check_times"),
        ({"check_times": ["08:00:30"]}, "body.check_times"),
        ({"check_times": ["25:00"]}, "body.check_times.0"),
        ({"check_times": [*every_hour, "00:30"]}, "body.check_times"),
    ):
        response = save(first, **schedule)
        assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT, schedule
        assert field in [error["field"] for error in response.json()["errors"]], (
            schedule,
            response.json(),
        )
    assert first.get("/schedule").json()["is_default"] is True
    assert save(first, check_times=every_hour).status_code == HTTPStatus.OK


def test_c8_one_users_schedule_is_never_seen_or_changed_by_another(two_users: TwoUsers) -> None:
    first, second = two_users
    mine = save(first, check_times=["07:45"]).json()

    seen_by_second = second.get("/schedule").json()
    save(second, interval_minutes=60)

    assert seen_by_second["is_default"] is True
    assert first.get("/schedule").json() == mine


def test_wi041_c2_the_schedule_gives_the_longest_check_the_operator_allows(
    api_settings: Settings, two_users: TwoUsers, channel_resolver: FakeChannelResolver
) -> None:
    settings = api_settings.model_copy(update={"sync_max_days": 14})
    with TestClient(create_app(settings, channel_resolver=channel_resolver)) as client:
        first = two_users.first
        user = SignedInUser(first.id, first.username, first.session_token, client)

        assert user.get("/schedule").json()["max_check_days"] == 14
