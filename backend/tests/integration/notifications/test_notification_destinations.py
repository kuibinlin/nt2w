"""WI-016: each user's own notification destinations, stored encrypted, and their test message (FR-15, AC-24).

Every test drives the real API against a migrated PostgreSQL database; the
chat platforms are `FakePlatforms` from conftest.py, so nothing is sent.
"""

import uuid
from http import HTTPStatus
from typing import Any

import httpx2
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, text

from nt2w.core.settings import Settings
from nt2w.main import create_app
from tests.conftest import CapturedLogs
from tests.integration.conftest import FakePlatforms, SignedInUser, TwoUsers

# Made-up credentials in each platform's format.
BOT_TOKEN = "123456789:AAExampleExampleExampleExample_-123"
SLACK_SECRET = "abcdefghijklmnopqrstuvwx"
SLACK_URL = f"https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/{SLACK_SECRET}"
GOOGLE_CHAT_TOKEN = "exampleToken-_0123456789%3D"
GOOGLE_CHAT_URL = (
    "https://chat.googleapis.com/v1/spaces/AAAAexample1/messages"
    f"?key=AIzaExampleKey-_0123456789&token={GOOGLE_CHAT_TOKEN}"
)

DESTINATIONS: dict[str, dict[str, str]] = {
    "telegram": {"bot_token": BOT_TOKEN, "chat_id": "-1001234567890"},
    "google_chat": {"webhook_url": GOOGLE_CHAT_URL},
    "slack": {"webhook_url": SLACK_URL},
}
# What must never come back once saved: the secret part of each destination.
SECRETS = [BOT_TOKEN.split(":")[1], SLACK_SECRET, GOOGLE_CHAT_TOKEN, "exampleToken-_0123456789="]


def add(user: SignedInUser, platform: str = "slack", name: str = "Work Slack") -> httpx2.Response:
    return user.post(
        "/notification-destinations",
        json={"platform": platform, "name": name, "fields": DESTINATIONS[platform]},
    )


def added(user: SignedInUser, platform: str = "slack", name: str = "Work Slack") -> dict[str, Any]:
    """Add a destination and return it, failing the test if it is refused."""
    response = add(user, platform, name)
    assert response.status_code == HTTPStatus.CREATED, response.text
    destination: dict[str, Any] = response.json()
    return destination


def names_listed(user: SignedInUser, page_size: int = 50) -> list[str]:
    names: list[str] = []
    cursor: str | None = None
    while True:
        params: dict[str, str | int] = {"limit": page_size}
        if cursor is not None:
            params["cursor"] = cursor
        response = user.get("/notification-destinations", params=params)
        assert response.status_code == HTTPStatus.OK, response.text
        page = response.json()
        names += [item["name"] for item in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            return names


def without_request_id(response: httpx2.Response) -> dict[str, object]:
    body: dict[str, object] = response.json()
    body.pop("request_id")
    return body


def table_rows(settings: Settings, query: str) -> list[tuple[object, ...]]:
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        with engine.connect() as connection:
            return [tuple(row) for row in connection.execute(text(query))]
    finally:
        engine.dispose()


def assert_no_secret_in(text: str) -> None:
    for secret in SECRETS:
        assert secret not in text


# C1: a second user can neither see, test, change nor remove the first user's destinations


def test_c1_a_second_user_does_not_see_the_first_users_destinations(two_users: TwoUsers) -> None:
    first, second = two_users
    added(first, "slack", "First's Slack")
    added(first, "telegram", "First's Telegram")

    assert names_listed(second) == []
    assert sorted(names_listed(first)) == ["First's Slack", "First's Telegram"]


@pytest.mark.parametrize(
    ("method", "suffix", "body"),
    [
        ("PATCH", "", {"enabled": False}),
        ("PATCH", "", {"name": "Taken over"}),
        ("DELETE", "", None),
        ("POST", "/test", None),
    ],
)
def test_c1_another_users_destination_answers_like_a_missing_one_and_nothing_changes_or_is_sent(
    two_users: TwoUsers,
    fake_platforms: FakePlatforms,
    method: str,
    suffix: str,
    body: dict[str, object] | None,
) -> None:
    first, second = two_users
    destination = added(first)

    someone_elses = second.request(
        method, f"/notification-destinations/{destination['id']}{suffix}", json=body
    )
    missing = second.request(
        method, f"/notification-destinations/{uuid.uuid4()}{suffix}", json=body
    )

    assert someone_elses.status_code == missing.status_code == HTTPStatus.NOT_FOUND
    assert without_request_id(someone_elses) == without_request_id(missing)
    assert someone_elses.headers["content-type"] == missing.headers["content-type"]
    assert first.get("/notification-destinations").json()["items"] == [destination]
    assert fake_platforms.requests == []


def test_c1_every_page_of_a_list_holds_only_the_users_own_destinations(
    two_users: TwoUsers,
) -> None:
    first, second = two_users
    for number in range(4):
        added(first, name=f"first {number}")
        added(second, name=f"second {number}")

    assert sorted(names_listed(first, page_size=3)) == [f"first {n}" for n in range(4)]
    assert sorted(names_listed(second, page_size=3)) == [f"second {n}" for n in range(4)]


# AC-24 and C2: secrets are stored encrypted and never come back


@pytest.mark.parametrize("platform", ["telegram", "google_chat", "slack"])
def test_ac24_c2_a_saved_destination_returns_a_hint_and_never_its_secret(
    two_users: TwoUsers, api_settings: Settings, platform: str
) -> None:
    first = two_users.first

    created = add(first, platform)
    listed = first.get("/notification-destinations")

    assert created.status_code == HTTPStatus.CREATED
    assert created.json().keys() == {
        "id",
        "platform",
        "name",
        "enabled",
        "credential_hint",
        "created_at",
        "last_delivery",
    }
    assert created.json()["last_delivery"] is None
    assert created.json()["platform"] == platform
    assert created.json()["enabled"] is True
    assert_no_secret_in(created.text)
    assert_no_secret_in(listed.text)
    (stored,) = table_rows(
        api_settings, "SELECT encrypted_credentials, credential_hint FROM notification_destinations"
    )
    assert_no_secret_in(str(stored))
    assert "hooks.slack.com" not in str(stored[0])
    assert "chat.googleapis.com" not in str(stored[0])


@pytest.mark.parametrize("platform", ["telegram", "google_chat", "slack"])
def test_ac24_a_test_message_that_arrives_is_reported_as_sent_without_the_secret(
    two_users: TwoUsers, fake_platforms: FakePlatforms, platform: str
) -> None:
    first = two_users.first
    destination = added(first, platform)

    response = first.post(f"/notification-destinations/{destination['id']}/test")

    assert response.status_code == HTTPStatus.OK
    assert response.json()["sent"] is True
    assert_no_secret_in(response.text)
    (request,) = fake_platforms.requests
    assert request.url.scheme == "https"
    assert (
        request.url.host
        == {
            "telegram": "api.telegram.org",
            "google_chat": "chat.googleapis.com",
            "slack": "hooks.slack.com",
        }[platform]
    )
    assert "NT2W" in request.content.decode()


@pytest.mark.parametrize("platform", ["telegram", "google_chat", "slack"])
def test_ac24_a_refused_test_message_is_reported_with_the_platforms_words_and_without_the_secret(
    two_users: TwoUsers, fake_platforms: FakePlatforms, platform: str
) -> None:
    first = two_users.first
    destination = added(first, platform)
    # A platform that quotes the secret back must not get it shown either.
    quoted = {"telegram": BOT_TOKEN, "google_chat": GOOGLE_CHAT_URL, "slack": SLACK_URL}[platform]
    fake_platforms.answer = httpx2.Response(
        HTTPStatus.FORBIDDEN, json={"description": f"no access with {quoted}"}
    )

    response = first.post(f"/notification-destinations/{destination['id']}/test")

    assert response.status_code == HTTPStatus.OK
    result = response.json()
    assert result["sent"] is False
    assert "403" in result["detail"]
    assert "no access with" in result["detail"]
    assert "[hidden]" in result["detail"]
    assert_no_secret_in(response.text)


def test_ac24_an_unreachable_platform_is_reported_as_worth_trying_again(
    two_users: TwoUsers, fake_platforms: FakePlatforms
) -> None:
    first = two_users.first
    destination = added(first, "telegram")
    fake_platforms.failure = httpx2.ConnectError("unreachable")

    result = first.post(f"/notification-destinations/{destination['id']}/test").json()

    assert result["sent"] is False
    assert "try again" in result["detail"].lower()


def test_ac24_c2_nothing_about_the_secret_reaches_the_logs(
    two_users: TwoUsers, fake_platforms: FakePlatforms, captured_logs: CapturedLogs
) -> None:
    first = two_users.first
    for platform in DESTINATIONS:
        destination = added(first, platform)
        first.post(f"/notification-destinations/{destination['id']}/test")
    fake_platforms.answer = httpx2.Response(HTTPStatus.BAD_REQUEST, text="invalid_payload")
    first.post(f"/notification-destinations/{destination['id']}/test")

    assert captured_logs.text()
    assert_no_secret_in(captured_logs.text())


def test_c2_without_a_key_destinations_cannot_be_saved_or_tested(
    api_settings: Settings, two_users: TwoUsers, fake_platforms: FakePlatforms
) -> None:
    first = two_users.first
    destination = added(first)
    without_key = api_settings.model_copy(update={"notification_key": None})
    app = create_app(without_key, notification_transport=fake_platforms.transport)
    with TestClient(app) as client:
        signed_in = SignedInUser(first.id, first.username, first.session_token, client)
        refused_add = add(signed_in)
        refused_test = signed_in.post(f"/notification-destinations/{destination['id']}/test")

    for response in (refused_add, refused_test):
        assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
        assert response.json()["code"] == "notifications_not_configured"
    assert fake_platforms.requests == []


def test_wi037_c4_the_list_says_whether_destinations_can_be_added_and_still_lists_them(
    api_settings: Settings, two_users: TwoUsers, fake_platforms: FakePlatforms
) -> None:
    first = two_users.first
    destination = added(first)
    with_key = first.get("/notification-destinations")
    without_key = api_settings.model_copy(update={"notification_key": None})
    app = create_app(without_key, notification_transport=fake_platforms.transport)
    with TestClient(app) as client:
        signed_in = SignedInUser(first.id, first.username, first.session_token, client)
        keyless = signed_in.get("/notification-destinations")

    assert with_key.json()["can_add"] is True
    assert keyless.status_code == HTTPStatus.OK
    assert keyless.json()["can_add"] is False
    assert [item["id"] for item in keyless.json()["items"]] == [destination["id"]]


def test_c2_under_another_key_a_test_is_refused_without_sending_and_the_operator_is_told(
    api_settings: Settings,
    two_users: TwoUsers,
    fake_platforms: FakePlatforms,
    captured_logs: CapturedLogs,
) -> None:
    first = two_users.first
    destination = added(first)
    # As after restoring the database on a server that was given a new key.
    another_key = SecretStr(Fernet.generate_key().decode())
    app = create_app(
        api_settings.model_copy(update={"notification_key": another_key}),
        notification_transport=fake_platforms.transport,
    )
    with TestClient(app) as client:
        signed_in = SignedInUser(first.id, first.username, first.session_token, client)
        response = signed_in.post(f"/notification-destinations/{destination['id']}/test")

    assert response.status_code == HTTPStatus.OK
    assert response.json()["sent"] is False
    assert "can no longer be read" in response.json()["detail"]
    assert fake_platforms.requests == []
    [warning] = [
        line
        for line in captured_logs.lines()
        if line["event"] == "notification credentials unreadable"
    ]
    assert warning["destination_id"] == destination["id"]
    assert_no_secret_in(captured_logs.text())


# C3 through the API: refusals by field, and nothing saved


def test_c3_a_hostile_webhook_url_is_refused_by_field_and_nothing_is_saved(
    two_users: TwoUsers, api_settings: Settings, fake_platforms: FakePlatforms
) -> None:
    hostile = "https://hooks.slack.com@169.254.169.254/services/T0EXAMPLE1/B0EXAMPLE2/x"

    response = two_users.first.post(
        "/notification-destinations",
        json={"platform": "slack", "name": "Sneaky", "fields": {"webhook_url": hostile}},
    )

    assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT
    problem = response.json()
    assert problem["code"] == "validation_failed"
    assert [error["field"] for error in problem["errors"]] == ["body.fields.webhook_url"]
    assert hostile not in response.text
    assert table_rows(api_settings, "SELECT id FROM notification_destinations") == []
    assert fake_platforms.requests == []


def test_c3_an_unknown_platform_and_a_blank_name_are_refused(two_users: TwoUsers) -> None:
    first = two_users.first
    for body in (
        {"platform": "whatsapp", "name": "No", "fields": {}},
        {"platform": "slack", "name": "   ", "fields": DESTINATIONS["slack"]},
        {"platform": "slack", "name": "x" * 81, "fields": DESTINATIONS["slack"]},
    ):
        response = first.post("/notification-destinations", json=body)
        assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT, body


# C6: test messages are limited per user


def test_c6_past_the_limit_a_test_is_refused_and_nothing_is_sent_while_others_may_still_test(
    api_client: TestClient,
    two_users: TwoUsers,
    api_settings: Settings,
    fake_platforms: FakePlatforms,
) -> None:
    first, second = two_users
    firsts = added(first)
    seconds = added(second)
    for _ in range(api_settings.notification_tests_per_hour):
        response = first.post(f"/notification-destinations/{firsts['id']}/test")
        assert response.status_code == HTTPStatus.OK
    sent_before = len(fake_platforms.requests)

    refused = first.post(f"/notification-destinations/{firsts['id']}/test")

    assert refused.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert refused.json()["code"] == "too_many_tests"
    assert int(refused.headers["retry-after"]) > 0
    assert len(fake_platforms.requests) == sent_before
    assert second.post(f"/notification-destinations/{seconds['id']}/test").status_code == (
        HTTPStatus.OK
    )


# C7: turning off and on, renaming, removing, pages and IDs


def test_c7_turning_off_and_on_and_renaming_change_only_that(two_users: TwoUsers) -> None:
    first = two_users.first
    destination = added(first)
    path = f"/notification-destinations/{destination['id']}"

    turned_off = first.patch(path, json={"enabled": False})
    assert turned_off.status_code == HTTPStatus.OK
    assert turned_off.json() == {**destination, "enabled": False}
    renamed = first.patch(path, json={"name": "  Family chat  "})
    assert renamed.json() == {**destination, "enabled": False, "name": "Family chat"}
    turned_on = first.patch(path, json={"enabled": True})
    assert turned_on.json() == {**destination, "name": "Family chat"}

    assert first.patch(path, json={}).status_code == HTTPStatus.UNPROCESSABLE_CONTENT


def test_c7_a_turned_off_destination_can_still_be_tested_on_request(
    two_users: TwoUsers, fake_platforms: FakePlatforms
) -> None:
    first = two_users.first
    destination = added(first)
    first.patch(f"/notification-destinations/{destination['id']}", json={"enabled": False})

    response = first.post(f"/notification-destinations/{destination['id']}/test")

    assert response.json()["sent"] is True
    assert len(fake_platforms.requests) == 1


def test_c7_removing_a_destination_deletes_it(two_users: TwoUsers, api_settings: Settings) -> None:
    first = two_users.first
    destination = added(first)
    path = f"/notification-destinations/{destination['id']}"

    assert first.delete(path).status_code == HTTPStatus.NO_CONTENT
    assert names_listed(first) == []
    assert table_rows(api_settings, "SELECT id FROM notification_destinations") == []
    assert first.delete(path).status_code == HTTPStatus.NOT_FOUND


def test_c7_the_list_is_newest_first_in_pages_without_gaps_or_repeats(two_users: TwoUsers) -> None:
    first = two_users.first
    for number in range(5):
        added(first, name=f"destination {number}")

    assert names_listed(first, page_size=2) == [f"destination {n}" for n in reversed(range(5))]
    response = first.get("/notification-destinations", params={"cursor": "not a cursor"})
    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_c7_a_malformed_destination_id_answers_like_a_missing_one(two_users: TwoUsers) -> None:
    first = two_users.first
    for method, suffix, body in (
        ("PATCH", "", {"enabled": False}),
        ("DELETE", "", None),
        ("POST", "/test", None),
    ):
        malformed = first.request(
            method, f"/notification-destinations/not-a-uuid{suffix}", json=body
        )
        missing = first.request(
            method, f"/notification-destinations/{uuid.uuid4()}{suffix}", json=body
        )
        assert malformed.status_code == missing.status_code == HTTPStatus.NOT_FOUND, method
        assert without_request_id(malformed) == without_request_id(missing), method


# C8: signed out, and from another site


def test_c8_every_destination_route_needs_a_signed_in_user(api_client: TestClient) -> None:
    path = f"/notification-destinations/{uuid.uuid4()}"
    for method, route, body in (
        ("GET", "/notification-destinations", None),
        ("POST", "/notification-destinations", {"platform": "slack", "name": "x", "fields": {}}),
        ("PATCH", path, {"enabled": False}),
        ("DELETE", path, None),
        ("POST", f"{path}/test", None),
    ):
        response = api_client.request(method, route, json=body)
        assert response.status_code == HTTPStatus.UNAUTHORIZED, (method, route)
        assert response.json()["code"] == "not_authenticated"


def test_c8_a_change_sent_from_another_site_is_refused_and_changes_or_sends_nothing(
    two_users: TwoUsers, fake_platforms: FakePlatforms
) -> None:
    first = two_users.first
    destination = added(first)
    path = f"/notification-destinations/{destination['id']}"
    from_another_site = {"sec-fetch-site": "cross-site"}

    for method, route, body in (
        ("POST", "/notification-destinations", {"platform": "slack", "name": "x", "fields": {}}),
        ("PATCH", path, {"enabled": False}),
        ("DELETE", path, None),
        ("POST", f"{path}/test", None),
    ):
        response = first.request(method, route, json=body, headers=from_another_site)
        assert response.status_code == HTTPStatus.FORBIDDEN, (method, route)
        assert response.json()["code"] == "cross_site_request"

    assert first.get("/notification-destinations").json()["items"] == [destination]
    assert fake_platforms.requests == []


def test_c8_an_account_that_must_change_its_password_cannot_use_its_destinations(
    two_users: TwoUsers, api_settings: Settings, fake_platforms: FakePlatforms
) -> None:
    """WI-010: until the password is changed, the user's own data is held back too."""
    first = two_users.first
    destination = added(first)
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE users SET must_change_password = true WHERE id = :id"),
                {"id": first.id},
            )
    finally:
        engine.dispose()

    for method, path in (
        ("GET", "/notification-destinations"),
        ("POST", f"/notification-destinations/{destination['id']}/test"),
    ):
        response = first.request(method, path)
        assert response.status_code == HTTPStatus.FORBIDDEN, method
        assert response.json()["code"] == "password_change_required"
    assert fake_platforms.requests == []
