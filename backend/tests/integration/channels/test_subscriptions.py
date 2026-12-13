"""WI-009: following channels, and keeping each user's subscriptions their own (FR-02, FR-03).

Every test drives the real API against a migrated PostgreSQL database; YouTube
is the fake resolver from conftest.py.
"""

import asyncio
import uuid
from http import HTTPStatus
from typing import Any
from zoneinfo import ZoneInfo

import httpx2
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.channels import service
from nt2w.channels.youtube import YouTubeUnavailable
from nt2w.core.database import create_database_engine
from nt2w.core.settings import Settings
from tests.integration.conftest import FakeChannelResolver, SignedInUser, TwoUsers

# Made-up channel IDs in YouTube's format: "UC" and 22 more characters.
CHANNEL_ID = "UCabcdefghijklmnopqrstuv"
OTHER_CHANNEL_ID = "UC0123456789_-ABCDEFGHIJ"
HANDLE_PAGE = "https://www.youtube.com/@examplechannel"


def follow(user: SignedInUser, link: str) -> httpx2.Response:
    return user.post("/subscriptions", json={"channel": link})


def followed(user: SignedInUser, link: str) -> dict[str, Any]:
    """Follow a channel and return the new subscription, failing the test if it is refused."""
    response = follow(user, link)
    assert response.status_code == HTTPStatus.CREATED, response.text
    subscription: dict[str, Any] = response.json()
    return subscription


def channel_ids_listed(user: SignedInUser, page_size: int = 50) -> list[str]:
    """The YouTube IDs of every channel the user's list shows, reading it page by page."""
    channel_ids: list[str] = []
    cursor: str | None = None
    while True:
        params: dict[str, str | int] = {"limit": page_size}
        if cursor is not None:
            params["cursor"] = cursor
        response = user.get("/subscriptions", params=params)
        assert response.status_code == HTTPStatus.OK, response.text
        page = response.json()
        channel_ids += [item["channel"]["youtube_channel_id"] for item in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            return channel_ids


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


def made_up_channel_id(number: int) -> str:
    return f"UC{number:022d}"


# AC-01: one channel, however it was written; one subscription per user


def test_ac01_two_users_following_one_channel_by_different_links_share_one_channel(
    two_users: TwoUsers, channel_resolver: FakeChannelResolver, api_settings: Settings
) -> None:
    channel_resolver.add(HANDLE_PAGE, CHANNEL_ID, "Example Channel")
    first, second = two_users

    by_handle = followed(first, "https://www.youtube.com/@examplechannel/videos")
    by_id = followed(second, f"https://m.youtube.com/channel/{CHANNEL_ID}?view=0")

    assert by_handle["channel"] == by_id["channel"]
    assert table_rows(api_settings, "SELECT youtube_channel_id, name FROM channels") == [
        (CHANNEL_ID, "Example Channel")
    ]
    assert len(table_rows(api_settings, "SELECT id FROM subscriptions")) == 2


def test_ac01_a_bare_id_and_a_channel_url_resolve_without_youtube(
    two_users: TwoUsers, channel_resolver: FakeChannelResolver
) -> None:
    subscription = followed(two_users.first, f"  {CHANNEL_ID}  ")
    followed(two_users.second, f"youtube.com/channel/{CHANNEL_ID}")

    assert channel_resolver.pages_looked_up == []
    assert subscription["channel"] == {
        "youtube_channel_id": CHANNEL_ID,
        "name": None,
        "youtube_url": f"https://www.youtube.com/channel/{CHANNEL_ID}",
    }
    assert subscription["enabled"] is True
    assert subscription["initial_sync_completed_at"] is None


# C2: a second user can neither see, change nor remove the first user's subscriptions


def test_c2_a_second_user_does_not_see_the_first_users_subscriptions(
    two_users: TwoUsers,
) -> None:
    first, second = two_users
    followed(first, CHANNEL_ID)
    followed(first, OTHER_CHANNEL_ID)

    assert channel_ids_listed(second) == []
    assert sorted(channel_ids_listed(first)) == sorted([CHANNEL_ID, OTHER_CHANNEL_ID])


def test_c2_changing_another_users_subscription_answers_like_a_missing_one_and_changes_nothing(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first, second = two_users
    subscription_id = followed(first, CHANNEL_ID)["id"]

    someone_elses = second.patch(f"/subscriptions/{subscription_id}", json={"enabled": False})
    missing = second.patch(f"/subscriptions/{uuid.uuid4()}", json={"enabled": False})

    assert someone_elses.status_code == missing.status_code == HTTPStatus.NOT_FOUND
    assert without_request_id(someone_elses) == without_request_id(missing)
    assert someone_elses.headers["content-type"] == missing.headers["content-type"]
    assert table_rows(api_settings, "SELECT enabled FROM subscriptions") == [(True,)]


def test_c2_removing_another_users_subscription_answers_like_a_missing_one_and_removes_nothing(
    two_users: TwoUsers,
) -> None:
    first, second = two_users
    subscription_id = followed(first, CHANNEL_ID)["id"]

    someone_elses = second.delete(f"/subscriptions/{subscription_id}")
    missing = second.delete(f"/subscriptions/{uuid.uuid4()}")

    assert someone_elses.status_code == missing.status_code == HTTPStatus.NOT_FOUND
    assert without_request_id(someone_elses) == without_request_id(missing)
    assert channel_ids_listed(first) == [CHANNEL_ID]


def test_c2_the_owner_still_controls_a_channel_both_users_follow(two_users: TwoUsers) -> None:
    first, second = two_users
    firsts = followed(first, CHANNEL_ID)
    seconds = followed(second, CHANNEL_ID)

    assert second.delete(f"/subscriptions/{firsts['id']}").status_code == HTTPStatus.NOT_FOUND
    assert second.delete(f"/subscriptions/{seconds['id']}").status_code == HTTPStatus.NO_CONTENT

    assert channel_ids_listed(first) == [CHANNEL_ID]
    assert channel_ids_listed(second) == []


# C3: lists are filtered in the query, and nothing tells one user about another


def test_c3_every_page_of_a_list_holds_only_the_users_own_subscriptions(
    two_users: TwoUsers,
) -> None:
    first, second = two_users
    firsts = [made_up_channel_id(number) for number in range(5)]
    seconds = [made_up_channel_id(number) for number in range(3, 9)]
    # Interleaved, so that a page boundary falls between the two users' rows.
    for first_channel, second_channel in zip(firsts, seconds, strict=False):
        followed(first, first_channel)
        followed(second, second_channel)
    for channel_id in seconds[len(firsts) :]:
        followed(second, channel_id)

    assert sorted(channel_ids_listed(first, page_size=2)) == sorted(firsts)
    assert sorted(channel_ids_listed(second, page_size=2)) == sorted(seconds)


def test_c3_following_a_channel_someone_else_follows_reveals_no_count_and_no_person(
    two_users: TwoUsers,
) -> None:
    # The answer has the same fields either way. A channel's name, once known,
    # is shared content (FR-02), so it may show that the channel is known here.
    first, second = two_users
    followed(first, CHANNEL_ID)

    shared = followed(second, CHANNEL_ID)
    new = followed(second, OTHER_CHANNEL_ID)

    assert shared.keys() == new.keys()
    assert shared["channel"].keys() == new["channel"].keys()
    listed = second.get("/subscriptions").json()
    assert listed.keys() == {"items", "next_cursor"}


# C4: no duplicate subscription, and one channel however many add it at once


def test_c4_following_the_same_channel_twice_in_any_form_is_refused(
    two_users: TwoUsers, channel_resolver: FakeChannelResolver
) -> None:
    channel_resolver.add(HANDLE_PAGE, CHANNEL_ID, "Example Channel")
    first = two_users.first
    followed(first, CHANNEL_ID)

    for link in (CHANNEL_ID, "@examplechannel", f"https://www.youtube.com/channel/{CHANNEL_ID}"):
        response = follow(first, link)
        assert response.status_code == HTTPStatus.CONFLICT, link
        assert response.json()["code"] == "already_subscribed"

    assert channel_ids_listed(first) == [CHANNEL_ID]


TIMEZONE = ZoneInfo("Asia/Singapore")


def test_c4_two_users_adding_a_new_channel_at_the_same_moment_make_one_channel(
    two_users: TwoUsers, api_settings: Settings, channel_resolver: FakeChannelResolver
) -> None:
    async def follow_at_once() -> None:
        engine = create_database_engine(api_settings)
        try:
            async with (
                AsyncSession(engine, expire_on_commit=False) as one,
                AsyncSession(engine, expire_on_commit=False) as other,
            ):
                await asyncio.gather(
                    service.follow_channel(
                        one,
                        channel_resolver,
                        two_users.first.id,
                        CHANNEL_ID,
                        TIMEZONE,
                        channel_limit=10,
                        follows_per_hour=10,
                    ),
                    service.follow_channel(
                        other,
                        channel_resolver,
                        two_users.second.id,
                        CHANNEL_ID,
                        TIMEZONE,
                        channel_limit=10,
                        follows_per_hour=10,
                    ),
                )
        finally:
            await engine.dispose()

    asyncio.run(follow_at_once())

    assert len(table_rows(api_settings, "SELECT id FROM channels")) == 1
    assert len(table_rows(api_settings, "SELECT id FROM subscriptions")) == 2


# C5: what the user pasted is checked, and YouTube's answer is reported


def test_c5_a_link_that_is_not_a_channel_is_refused_before_youtube_is_asked(
    two_users: TwoUsers, channel_resolver: FakeChannelResolver, api_settings: Settings
) -> None:
    for link in (
        "https://example.org/@examplechannel",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "UCtooshort",
        "",
    ):
        response = follow(two_users.first, link)
        assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT, link
        assert response.json()["code"] in {"invalid_channel_link", "validation_failed"}, link

    assert channel_resolver.pages_looked_up == []
    assert table_rows(api_settings, "SELECT id FROM channels") == []


def test_c5_a_handle_youtube_does_not_know_is_refused_without_a_row(
    two_users: TwoUsers, channel_resolver: FakeChannelResolver, api_settings: Settings
) -> None:
    response = follow(two_users.first, "@nobodyhere")

    assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT
    assert response.json()["code"] == "channel_not_found"
    assert channel_resolver.pages_looked_up == ["https://www.youtube.com/@nobodyhere"]
    assert table_rows(api_settings, "SELECT id FROM channels") == []


def test_c5_a_failed_lookup_is_reported_without_a_row(
    two_users: TwoUsers, channel_resolver: FakeChannelResolver, api_settings: Settings
) -> None:
    channel_resolver.failure = YouTubeUnavailable()

    response = follow(two_users.first, "https://www.youtube.com/c/SomeName")

    assert response.status_code == HTTPStatus.BAD_GATEWAY
    assert response.json()["code"] == "youtube_unavailable"
    assert table_rows(api_settings, "SELECT id FROM channels") == []
    assert table_rows(api_settings, "SELECT id FROM subscriptions") == []


# C6: pausing, resuming and removing


def test_c6_pausing_and_resuming_change_only_whether_the_subscription_is_enabled(
    two_users: TwoUsers,
) -> None:
    first = two_users.first
    subscription = followed(first, CHANNEL_ID)

    paused = first.patch(f"/subscriptions/{subscription['id']}", json={"enabled": False})
    assert paused.status_code == HTTPStatus.OK
    assert paused.json() == {**subscription, "enabled": False}

    resumed = first.patch(f"/subscriptions/{subscription['id']}", json={"enabled": True})
    assert resumed.json() == subscription


def test_c6_removing_a_subscription_keeps_the_shared_channel_and_other_subscriptions(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first, second = two_users
    subscription = followed(first, CHANNEL_ID)
    followed(second, CHANNEL_ID)

    response = first.delete(f"/subscriptions/{subscription['id']}")

    assert response.status_code == HTTPStatus.NO_CONTENT
    assert channel_ids_listed(first) == []
    assert channel_ids_listed(second) == [CHANNEL_ID]
    assert table_rows(api_settings, "SELECT youtube_channel_id FROM channels") == [(CHANNEL_ID,)]
    assert first.delete(f"/subscriptions/{subscription['id']}").status_code == (
        HTTPStatus.NOT_FOUND
    )


def test_wi029_c6_removing_a_subscription_records_when_the_channel_was_last_followed(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    subscription = followed(two_users.first, CHANNEL_ID)
    never_left = "SELECT last_followed_at IS NULL FROM channels"
    assert table_rows(api_settings, never_left) == [(True,)]

    two_users.first.delete(f"/subscriptions/{subscription['id']}")

    left_just_now = "SELECT now() - last_followed_at < interval '1 minute' FROM channels"
    assert table_rows(api_settings, left_just_now) == [(True,)]


def test_wi015_c6_following_through_the_api_queues_each_users_own_initial_sync(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first, second = two_users

    followed(first, CHANNEL_ID)
    followed(second, CHANNEL_ID)

    runs = table_rows(
        api_settings,
        "SELECT r.user_id, r.status, p.stage, r.window_end - r.window_start < interval '3 days'"
        " FROM sync_history r JOIN processing_jobs p ON p.id = r.job_id ORDER BY r.started_at",
    )
    assert runs == [
        (first.id, "pending", "discovery", True),
        (second.id, "pending", "discovery", True),
    ]


# C7: pages, cursors and IDs in the address


def test_c7_the_list_is_newest_first_in_pages_that_join_without_gaps_or_repeats(
    two_users: TwoUsers,
) -> None:
    first = two_users.first
    channel_ids = [made_up_channel_id(number) for number in range(5)]
    for channel_id in channel_ids:
        followed(first, channel_id)

    first_page = first.get("/subscriptions", params={"limit": 2}).json()

    assert len(first_page["items"]) == 2
    assert first_page["next_cursor"] is not None
    assert channel_ids_listed(first, page_size=2) == list(reversed(channel_ids))


def test_c7_a_page_size_out_of_bounds_and_a_malformed_cursor_are_refused(
    two_users: TwoUsers,
) -> None:
    first = two_users.first

    for limit in (0, 101):
        response = first.get("/subscriptions", params={"limit": limit})
        assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT, limit

    for cursor in ("not a cursor", "W10", "WyJ4IiwgInkiXQ"):
        response = first.get("/subscriptions", params={"cursor": cursor})
        assert response.status_code == HTTPStatus.BAD_REQUEST, cursor
        assert response.json()["code"] == "bad_request"


def test_c7_a_malformed_subscription_id_answers_like_a_missing_one(two_users: TwoUsers) -> None:
    first = two_users.first

    for method, body in (("PATCH", {"enabled": False}), ("DELETE", None)):
        malformed = first.request(method, "/subscriptions/not-a-uuid", json=body)
        missing = first.request(method, f"/subscriptions/{uuid.uuid4()}", json=body)

        assert malformed.status_code == missing.status_code == HTTPStatus.NOT_FOUND, method
        assert without_request_id(malformed) == without_request_id(missing), method


# C8: signed out


def test_c8_every_subscription_route_needs_a_signed_in_user(api_client: TestClient) -> None:
    subscription_path = f"/subscriptions/{uuid.uuid4()}"
    requests = [
        ("GET", "/subscriptions", None),
        ("POST", "/subscriptions", {"channel": CHANNEL_ID}),
        ("PATCH", subscription_path, {"enabled": False}),
        ("DELETE", subscription_path, None),
        ("POST", f"{subscription_path}/first-sync", None),
    ]

    for method, path, body in requests:
        response = api_client.request(method, path, json=body)
        assert response.status_code == HTTPStatus.UNAUTHORIZED, (method, path)
        assert response.json()["code"] == "not_authenticated"


def test_c8_a_suspended_account_loses_its_subscriptions_at_once(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    subscription = followed(first, CHANNEL_ID)
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE users SET status = 'suspended' WHERE id = :id"), {"id": first.id}
            )
    finally:
        engine.dispose()

    for method, path, body in (
        ("GET", "/subscriptions", None),
        ("POST", "/subscriptions", {"channel": OTHER_CHANNEL_ID}),
        ("PATCH", f"/subscriptions/{subscription['id']}", {"enabled": False}),
        ("DELETE", f"/subscriptions/{subscription['id']}", None),
        ("POST", f"/subscriptions/{subscription['id']}/first-sync", None),
    ):
        response = first.request(method, path, json=body)
        assert response.status_code == HTTPStatus.UNAUTHORIZED, method


def test_c8_a_change_sent_from_another_site_is_refused_and_changes_nothing(
    two_users: TwoUsers,
) -> None:
    first = two_users.first
    subscription = followed(first, CHANNEL_ID)
    from_another_site = {"sec-fetch-site": "cross-site"}

    for method, path, body in (
        ("POST", "/subscriptions", {"channel": OTHER_CHANNEL_ID}),
        ("PATCH", f"/subscriptions/{subscription['id']}", {"enabled": False}),
        ("DELETE", f"/subscriptions/{subscription['id']}", None),
        ("POST", f"/subscriptions/{subscription['id']}/first-sync", None),
    ):
        response = first.request(method, path, json=body, headers=from_another_site)
        assert response.status_code == HTTPStatus.FORBIDDEN, method
        assert response.json()["code"] == "cross_site_request", method

    assert first.get("/subscriptions").json()["items"] == [subscription]
