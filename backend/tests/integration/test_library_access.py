"""WI-018: a user sees the videos of the channels they actively follow, and nothing else (FR-01, FR-02, AC-18).

Written before the code they test (a risky work item). Each test reads the
library of `two_user_library` (library_support.py) through the real API, or
asks the access rule itself, against a migrated PostgreSQL database.
"""

import asyncio
import uuid
from http import HTTPStatus
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from n2watch.accounts.tables import UserStatus
from n2watch.channels.service import video_is_visible_to
from n2watch.core.database import create_database_engine
from n2watch.core.pagination import ListPosition, encode_cursor
from n2watch.core.settings import Settings
from n2watch.videos.tables import TranscriptSegment, Video
from tests.integration.accounts_support import set_status
from tests.integration.conftest import SignedInUser
from tests.integration.library_support import (
    FIRST_SEES,
    FIRSTS,
    FIRSTS_CHANNEL,
    MISSING_VIDEO,
    SECOND_SEES,
    SECONDS,
    SHARED,
    SHARED_CHANNEL,
    SHARED_PROCESSING,
    UNFOLLOWED,
    TwoUserLibrary,
    assert_answered_as_missing,
    video_row_id,
)

LISTS = ("/feed", "/videos")


def listed(user: SignedInUser, path: str, page_size: int = 50, **params: str) -> list[str]:
    """The YouTube IDs of every video a list shows the user, read page by page."""
    video_ids: list[str] = []
    cursor: str | None = None
    while True:
        query: dict[str, str | int] = {"limit": page_size, **params}
        if cursor is not None:
            query["cursor"] = cursor
        response = user.get(path, params=query)
        assert response.status_code == HTTPStatus.OK, response.text
        page: dict[str, Any] = response.json()
        video_ids += [item["youtube_video_id"] for item in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            return video_ids


def set_enabled(user: SignedInUser, subscription_id: uuid.UUID, enabled: bool) -> None:
    response = user.patch(f"/subscriptions/{subscription_id}", json={"enabled": enabled})
    assert response.status_code == HTTPStatus.OK, response.text


def visible_by_the_rule(settings: Settings, user_id: uuid.UUID) -> list[str]:
    """The YouTube IDs of the videos the rule lets this user see, asked of the rule alone."""

    async def ask() -> list[str]:
        engine = create_database_engine(settings)
        try:
            async with AsyncSession(engine) as session:
                rows = await session.scalars(
                    select(Video.youtube_video_id)
                    .where(video_is_visible_to(user_id, Video.channel_id))
                    .order_by(Video.published_at.desc())
                )
                return list(rows)
        finally:
            await engine.dispose()

    return asyncio.run(ask())


def segments_visible_by_the_rule(settings: Settings, user_id: uuid.UUID) -> list[str]:
    """The YouTube IDs of the videos whose segments the rule lets this user see.

    Asked as search will ask it: from transcript segments, through a copy of
    `videos` under another name, so that the rule must use the column given.
    """

    async def ask() -> list[str]:
        video = aliased(Video, name="searched_video")
        engine = create_database_engine(settings)
        try:
            async with AsyncSession(engine) as session:
                rows = await session.scalars(
                    select(video.youtube_video_id)
                    .select_from(TranscriptSegment)
                    .join(video, video.id == TranscriptSegment.video_id)
                    .where(video_is_visible_to(user_id, video.channel_id))
                    .distinct()
                    .order_by(video.youtube_video_id)
                )
                return list(rows)
        finally:
            await engine.dispose()

    return asyncio.run(ask())


def row_id(settings: Settings, youtube_video_id: str) -> uuid.UUID:
    async def ask() -> uuid.UUID:
        engine = create_database_engine(settings)
        try:
            async with AsyncSession(engine) as session:
                return await video_row_id(session, youtube_video_id)
        finally:
            await engine.dispose()

    return asyncio.run(ask())


# AC-18: another user's video, or one of a channel nobody here follows, is not there at all


@pytest.mark.parametrize("suffix", ["", "/transcript"])
def test_ac18_a_video_of_a_channel_the_user_does_not_follow_is_answered_as_a_missing_one(
    two_user_library: TwoUserLibrary, suffix: str
) -> None:
    second = two_user_library.second
    for not_followed in (FIRSTS.youtube_video_id, UNFOLLOWED.youtube_video_id):
        assert_answered_as_missing(
            second, f"/videos/{not_followed}{suffix}", f"/videos/{MISSING_VIDEO}{suffix}"
        )


@pytest.mark.parametrize("suffix", ["", "/transcript"])
def test_ac18_a_malformed_video_id_is_answered_as_a_missing_one(
    two_user_library: TwoUserLibrary, suffix: str
) -> None:
    first = two_user_library.first
    for malformed in ("not-an-id", "sharedReady0", "%27%20OR%201%3D1", "UCsharedchannel000000000"):
        assert_answered_as_missing(
            first, f"/videos/{malformed}{suffix}", f"/videos/{MISSING_VIDEO}{suffix}"
        )


def test_ac18_lists_hold_only_videos_of_channels_the_user_follows(
    two_user_library: TwoUserLibrary,
) -> None:
    first, second = two_user_library.first, two_user_library.second
    for path in LISTS:
        assert listed(first, path) == FIRST_SEES
        assert listed(second, path) == SECOND_SEES


def test_ac18_filtering_by_a_channel_the_user_does_not_follow_gives_an_empty_list(
    two_user_library: TwoUserLibrary,
) -> None:
    second = two_user_library.second

    assert listed(second, "/videos", channel=FIRSTS_CHANNEL) == []
    assert listed(second, "/videos", channel=SHARED_CHANNEL) == [
        SHARED.youtube_video_id,
        SHARED_PROCESSING.youtube_video_id,
    ]


def test_ac18_a_followed_video_is_readable_in_full(two_user_library: TwoUserLibrary) -> None:
    second = two_user_library.second

    details = second.get(f"/videos/{SECONDS.youtube_video_id}")
    transcript = second.get(f"/videos/{SECONDS.youtube_video_id}/transcript")

    assert details.status_code == transcript.status_code == HTTPStatus.OK
    assert details.json()["summary"]["text"] == f"Summary of {SECONDS.youtube_video_id}."
    assert len(transcript.json()["segments"]) == 2


# C1: the rule follows the user's own subscriptions, as they are now


def test_c1_pausing_a_subscription_hides_its_channels_videos_everywhere_and_resuming_shows_them(
    two_user_library: TwoUserLibrary,
) -> None:
    first = two_user_library.first
    subscription_id = two_user_library.subscription(first, FIRSTS_CHANNEL)
    # Already read once: pausing hides what was seen, too.
    assert first.get(f"/videos/{FIRSTS.youtube_video_id}").status_code == HTTPStatus.OK

    set_enabled(first, subscription_id, False)

    for path in LISTS:
        assert listed(first, path) == [SHARED.youtube_video_id, SHARED_PROCESSING.youtube_video_id]
    for suffix in ("", "/transcript"):
        assert_answered_as_missing(
            first, f"/videos/{FIRSTS.youtube_video_id}{suffix}", f"/videos/{MISSING_VIDEO}{suffix}"
        )

    set_enabled(first, subscription_id, True)

    assert listed(first, "/feed") == FIRST_SEES
    assert first.get(f"/videos/{FIRSTS.youtube_video_id}").status_code == HTTPStatus.OK


def test_c1_removing_a_subscription_hides_its_channels_videos_and_keeps_them_for_others(
    two_user_library: TwoUserLibrary,
) -> None:
    first, second = two_user_library.first, two_user_library.second
    subscription_id = two_user_library.subscription(first, SHARED_CHANNEL)

    response = first.delete(f"/subscriptions/{subscription_id}")
    assert response.status_code == HTTPStatus.NO_CONTENT

    assert SHARED.youtube_video_id not in listed(first, "/videos")
    assert_answered_as_missing(
        first, f"/videos/{SHARED.youtube_video_id}", f"/videos/{MISSING_VIDEO}"
    )
    # Shared content stays for the other user who follows it (FR-02).
    assert listed(second, "/videos") == SECOND_SEES
    assert second.get(f"/videos/{SHARED.youtube_video_id}").status_code == HTTPStatus.OK


def test_c1_another_users_pause_changes_nothing_for_this_user(
    two_user_library: TwoUserLibrary,
) -> None:
    first, second = two_user_library.first, two_user_library.second

    set_enabled(second, two_user_library.subscription(second, SHARED_CHANNEL), False)

    assert listed(first, "/feed") == FIRST_SEES
    assert first.get(f"/videos/{SHARED.youtube_video_id}").status_code == HTTPStatus.OK
    assert listed(second, "/feed") == [SECONDS.youtube_video_id]


def test_c1_following_a_channel_shows_the_videos_it_already_has(
    two_user_library: TwoUserLibrary,
) -> None:
    """Shared content is reused when another user subscribes (FR-02), whenever it was published."""
    second = two_user_library.second

    response = second.post("/subscriptions", json={"channel": FIRSTS_CHANNEL})
    assert response.status_code == HTTPStatus.CREATED, response.text

    assert FIRSTS.youtube_video_id in listed(second, "/videos")
    assert second.get(f"/videos/{FIRSTS.youtube_video_id}/transcript").status_code == HTTPStatus.OK


def test_c1_the_rule_alone_gives_each_user_exactly_their_followed_videos(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    first, second = two_user_library.first, two_user_library.second

    assert visible_by_the_rule(api_settings, first.id) == FIRST_SEES
    assert visible_by_the_rule(api_settings, second.id) == SECOND_SEES
    assert visible_by_the_rule(api_settings, uuid.uuid4()) == []


def test_c1_the_rule_holds_in_a_query_that_starts_from_transcript_segments(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    first, second = two_user_library.first, two_user_library.second

    assert segments_visible_by_the_rule(api_settings, first.id) == sorted(
        [FIRSTS.youtube_video_id, SHARED.youtube_video_id]
    )
    assert segments_visible_by_the_rule(api_settings, second.id) == sorted(
        [SECONDS.youtube_video_id, SHARED.youtube_video_id]
    )


# C2: in the query, and for active accounts only


def test_c2_every_page_of_a_list_holds_only_what_the_user_may_see(
    two_user_library: TwoUserLibrary,
) -> None:
    """Pages of one: a page boundary falls between every visible and invisible video."""
    first, second = two_user_library.first, two_user_library.second
    for path in LISTS:
        assert listed(first, path, page_size=1) == FIRST_SEES
        assert listed(second, path, page_size=1) == SECOND_SEES


@pytest.mark.parametrize("status", [UserStatus.SUSPENDED, UserStatus.PENDING, UserStatus.REJECTED])
def test_c2_the_rule_gives_an_account_that_is_not_active_nothing(
    two_user_library: TwoUserLibrary, api_settings: Settings, status: UserStatus
) -> None:
    first = two_user_library.first

    set_status(api_settings, first.username, status)

    assert visible_by_the_rule(api_settings, first.id) == []
    for path in (
        *LISTS,
        f"/videos/{SHARED.youtube_video_id}",
        f"/videos/{SHARED.youtube_video_id}/transcript",
    ):
        assert first.get(path).status_code == HTTPStatus.UNAUTHORIZED, path


def test_c2_a_made_up_cursor_at_a_hidden_videos_place_shows_only_what_the_user_may_see(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    """A cursor only says where a page starts: one naming another user's video reveals nothing."""
    second = two_user_library.second
    hidden = FIRSTS.youtube_video_id
    position = ListPosition(two_user_library.published_at[hidden], row_id(api_settings, hidden))

    for path in LISTS:
        page = second.get(path, params={"cursor": encode_cursor(position)})
        assert page.status_code == HTTPStatus.OK, page.text
        shown = [item["youtube_video_id"] for item in page.json()["items"]]
        assert shown == [SECONDS.youtube_video_id]


def test_c2_filtering_by_a_paused_channel_gives_an_empty_list(
    two_user_library: TwoUserLibrary,
) -> None:
    first = two_user_library.first

    set_enabled(first, two_user_library.subscription(first, FIRSTS_CHANNEL), False)

    assert listed(first, "/videos", channel=FIRSTS_CHANNEL) == []


def test_c2_no_answer_carries_a_count_or_anything_about_another_user(
    two_user_library: TwoUserLibrary,
) -> None:
    first, second = two_user_library.first, two_user_library.second
    answers = [
        first.get("/feed").text,
        first.get("/videos").text,
        first.get(f"/videos/{SHARED.youtube_video_id}").text,
        first.get(f"/videos/{SHARED.youtube_video_id}/transcript").text,
    ]
    for answer in answers:
        # The username alone, "second", is part of `duration_seconds`.
        assert f'"{second.username}"' not in answer
        assert f"{second.username}@example.org" not in answer
        assert str(second.id) not in answer
        assert "count" not in answer and "total" not in answer
        # The job's internal error is not the user's to read.
        assert "PermanentJobError" not in answer and "/tmp/" not in answer


# C5: signed out


def test_c5_every_library_route_needs_a_signed_in_user(
    api_client: TestClient, two_user_library: TwoUserLibrary
) -> None:
    paths = [
        "/feed",
        "/videos",
        f"/videos/{SHARED.youtube_video_id}",
        f"/videos/{SHARED.youtube_video_id}/transcript",
    ]
    for path in paths:
        response = api_client.get(path)
        assert response.status_code == HTTPStatus.UNAUTHORIZED, path
        assert response.json()["code"] == "not_authenticated"
