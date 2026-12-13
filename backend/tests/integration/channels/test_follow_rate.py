"""One user follows or resumes at most `NT2W_FOLLOWS_PER_HOUR` channels in an hour (ADR-0020).

Each follow starts an initial sync, which asks YouTube about the channel, so a
burst of follows is a burst of work. Counted from the initial syncs, which a
removed channel leaves behind, so removing and following again does not reset
the count. Tested through the API with a limit of two.
"""

from collections.abc import Iterator
from http import HTTPStatus

import pytest
from fastapi.testclient import TestClient

from nt2w.core.settings import Settings
from nt2w.main import create_app
from tests.integration.accounts_support import run_sql
from tests.integration.conftest import FakeChannelResolver, SignedInUser, TwoUsers

LIMIT = 2
FIRST, SECOND, THIRD = (f"UC{number:022d}" for number in (1, 2, 3))


@pytest.fixture
def limited_users(
    api_settings: Settings, two_users: TwoUsers, channel_resolver: FakeChannelResolver
) -> Iterator[TwoUsers]:
    """The two users, on an API that lets each start following two channels an hour."""
    settings = api_settings.model_copy(update={"follows_per_hour": LIMIT})
    with TestClient(create_app(settings, channel_resolver=channel_resolver)) as client:
        yield TwoUsers(
            *(
                SignedInUser(user.id, user.username, user.session_token, client)
                for user in two_users
            )
        )


def follow(user: SignedInUser, channel: str) -> int:
    return user.post("/subscriptions", json={"channel": channel}).status_code


def remove_newest(user: SignedInUser) -> None:
    [newest, *_] = user.get("/subscriptions").json()["items"]
    user.delete(f"/subscriptions/{newest['id']}")


def test_a_follow_past_the_hourly_limit_is_refused_with_when_to_try_again_and_nothing_is_written(
    limited_users: TwoUsers, api_settings: Settings
) -> None:
    first = limited_users.first
    assert [follow(first, FIRST), follow(first, SECOND)] == [HTTPStatus.CREATED] * 2

    response = first.post("/subscriptions", json={"channel": THIRD})

    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert response.json()["code"] == "too_many_follows"
    assert response.json()["detail"].startswith(
        "You have reached the limit of 2 channels followed, resumed or retried in an hour. "
        "Try again in 60 minutes."
    )
    assert 3540 < int(response.headers["Retry-After"]) <= 3601
    assert (
        run_sql(api_settings, f"SELECT 1 FROM channels WHERE youtube_channel_id = '{THIRD}'") == []
    )
    assert run_sql(api_settings, "SELECT count(*) FROM subscriptions") == [(2,)]


def test_removing_a_channel_and_following_again_does_not_reset_the_count(
    limited_users: TwoUsers,
) -> None:
    first = limited_users.first
    follow(first, FIRST)
    remove_newest(first)
    follow(first, FIRST)
    remove_newest(first)

    assert follow(first, FIRST) == HTTPStatus.TOO_MANY_REQUESTS


def test_resuming_a_channel_whose_first_sync_failed_counts_as_a_follow(
    limited_users: TwoUsers, api_settings: Settings
) -> None:
    first = limited_users.first
    follow(first, FIRST)
    run_sql(api_settings, "UPDATE processing_jobs SET status = 'failed'")
    [subscription] = first.get("/subscriptions").json()["items"]
    first.patch(f"/subscriptions/{subscription['id']}", json={"enabled": False})
    first.patch(f"/subscriptions/{subscription['id']}", json={"enabled": True})

    assert follow(first, SECOND) == HTTPStatus.TOO_MANY_REQUESTS


def test_only_first_syncs_count_not_checks_asked_for_by_hand_or_by_the_schedule(
    limited_users: TwoUsers, api_settings: Settings
) -> None:
    first = limited_users.first
    follow(first, FIRST)
    follow(first, SECOND)
    run_sql(api_settings, "UPDATE sync_requests SET trigger_type = 'manual'")

    assert follow(first, THIRD) == HTTPStatus.CREATED


def test_follows_more_than_an_hour_ago_no_longer_count_and_the_wait_follows_the_oldest_counted(
    limited_users: TwoUsers, api_settings: Settings
) -> None:
    first = limited_users.first
    follow(first, FIRST)
    run_sql(api_settings, "UPDATE sync_requests SET created_at = now() - interval '61 minutes'")
    follow(first, SECOND)
    run_sql(
        api_settings,
        "UPDATE sync_requests SET created_at = now() - interval '50 minutes' "
        "WHERE created_at > now() - interval '1 minute'",
    )

    assert follow(first, THIRD) == HTTPStatus.CREATED
    response = first.post("/subscriptions", json={"channel": f"UC{4:022d}"})
    # Free again when the follow of 50 minutes ago is an hour old.
    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "Try again in 10 minutes." in response.json()["detail"]
    assert 540 < int(response.headers["Retry-After"]) <= 601


def test_another_user_has_a_limit_of_their_own(limited_users: TwoUsers) -> None:
    first, second = limited_users
    follow(first, FIRST)
    follow(first, SECOND)

    assert [follow(second, FIRST), follow(second, SECOND)] == [HTTPStatus.CREATED] * 2


def test_a_channel_already_followed_is_answered_as_such_at_the_limit(
    limited_users: TwoUsers,
) -> None:
    first = limited_users.first
    follow(first, FIRST)
    follow(first, SECOND)

    response = first.post("/subscriptions", json={"channel": FIRST})

    assert response.json()["code"] == "already_subscribed"


def test_at_the_channel_quota_too_the_quota_is_given_as_the_reason_since_waiting_frees_no_place(
    api_settings: Settings, two_users: TwoUsers, channel_resolver: FakeChannelResolver
) -> None:
    settings = api_settings.model_copy(
        update={"follows_per_hour": LIMIT, "channels_per_user": LIMIT}
    )
    with TestClient(create_app(settings, channel_resolver=channel_resolver)) as client:
        user = two_users.first
        first = SignedInUser(user.id, user.username, user.session_token, client)
        follow(first, FIRST)
        follow(first, SECOND)

        response = first.post("/subscriptions", json={"channel": THIRD})

    assert response.json()["code"] == "channel_limit_reached"


def test_wi039_c5_trying_a_failed_first_sync_again_past_the_limit_is_refused_and_starts_nothing(
    limited_users: TwoUsers, api_settings: Settings
) -> None:
    first = limited_users.first
    follow(first, FIRST)
    follow(first, SECOND)
    run_sql(api_settings, "UPDATE processing_jobs SET status = 'failed'")
    [newest, *_] = first.get("/subscriptions").json()["items"]

    response = first.post(f"/subscriptions/{newest['id']}/first-sync")

    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert response.json()["code"] == "too_many_follows"
    assert response.json()["detail"].startswith(
        "You have reached the limit of 2 channels followed, resumed or retried in an hour. "
        "Try again in 60 minutes."
    )
    assert 3540 < int(response.headers["Retry-After"]) <= 3601
    assert run_sql(api_settings, "SELECT count(*) FROM processing_jobs") == [(2,)]


def test_wi039_c5_trying_a_first_sync_again_counts_as_a_follow(
    limited_users: TwoUsers, api_settings: Settings
) -> None:
    first = limited_users.first
    follow(first, FIRST)
    run_sql(api_settings, "UPDATE processing_jobs SET status = 'failed'")
    [subscription] = first.get("/subscriptions").json()["items"]

    assert (
        first.post(f"/subscriptions/{subscription['id']}/first-sync").status_code == HTTPStatus.OK
    )
    refused = first.post("/subscriptions", json={"channel": SECOND})
    assert refused.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "channels followed, resumed or retried" in refused.json()["detail"]


def test_wi039_c9_resuming_a_channel_whose_first_sync_never_finished_past_the_limit_is_refused(
    limited_users: TwoUsers, api_settings: Settings
) -> None:
    first = limited_users.first
    follow(first, FIRST)
    follow(first, SECOND)
    [newest, *_] = first.get("/subscriptions").json()["items"]
    first.patch(f"/subscriptions/{newest['id']}", json={"enabled": False})

    response = first.patch(f"/subscriptions/{newest['id']}", json={"enabled": True})

    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert response.json()["detail"].startswith(
        "You have reached the limit of 2 channels followed, resumed or retried in an hour. "
        "Try again in 60 minutes."
    )
    assert 3540 < int(response.headers["Retry-After"]) <= 3601
    [still_paused, *_] = first.get("/subscriptions").json()["items"]
    assert still_paused["enabled"] is False
    assert run_sql(api_settings, "SELECT count(*) FROM sync_requests") == [(2,)]


def test_wi039_c9_resuming_a_channel_whose_first_sync_finished_is_not_limited(
    limited_users: TwoUsers, api_settings: Settings
) -> None:
    first = limited_users.first
    follow(first, FIRST)
    follow(first, SECOND)
    run_sql(api_settings, "UPDATE subscriptions SET initial_sync_completed_at = now()")
    [newest, *_] = first.get("/subscriptions").json()["items"]
    first.patch(f"/subscriptions/{newest['id']}", json={"enabled": False})

    response = first.patch(f"/subscriptions/{newest['id']}", json={"enabled": True})

    assert response.status_code == HTTPStatus.OK
    assert response.json()["enabled"] is True
