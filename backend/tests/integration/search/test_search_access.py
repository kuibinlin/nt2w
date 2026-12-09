"""WI-020 AC-18: a search finds, counts and shows only the videos the user may see (FR-02, spec §17.6).

On WI-018's two-user library: both users follow the shared channel; each
follows a channel of their own; nobody follows the fourth. Every ready video
has the same English or Chinese transcript, so the same search would find
every one of them if the access rule were missing.
"""

from typing import Any

import pytest

from tests.integration.conftest import SignedInUser
from tests.integration.library_support import (
    FIRSTS,
    FIRSTS_CHANNEL,
    SECONDS,
    SECONDS_CHANNEL,
    SHARED,
    SHARED_CHANNEL,
    UNFOLLOWED,
    UNFOLLOWED_CHANNEL,
    TwoUserLibrary,
)


def found(user: SignedInUser, **params: Any) -> list[str]:
    response = user.get("/search", params=params)
    assert response.status_code == 200, response.text
    return [video["youtube_video_id"] for video in response.json()["videos"]]


def test_ac18_each_user_finds_only_the_videos_of_channels_they_follow(
    two_user_library: TwoUserLibrary,
) -> None:
    """AC-18: `Singapore` is in the transcript of every ready English video."""
    first, second = two_user_library.first, two_user_library.second

    assert found(first, q="Singapore") == [SHARED.youtube_video_id]
    assert found(second, q="Singapore") == [SHARED.youtube_video_id, SECONDS.youtube_video_id]
    assert found(first, q="新加坡") == [FIRSTS.youtube_video_id]
    assert found(second, q="新加坡") == []


def test_ac18_a_search_too_short_for_the_indexes_also_finds_only_the_users_videos(
    two_user_library: TwoUserLibrary,
) -> None:
    """AC-18 for the scan of WI-030: `新加` is two characters, so no trigram index is read."""
    first, second = two_user_library.first, two_user_library.second

    assert found(first, q="新加") == [FIRSTS.youtube_video_id]
    assert found(second, q="新加") == []


@pytest.mark.parametrize(
    "hidden",
    [SECONDS.youtube_video_id, UNFOLLOWED.youtube_video_id],
    ids=["another-users-channel", "a-channel-nobody-follows"],
)
def test_ac18_a_videos_own_title_and_summary_do_not_find_it_for_someone_who_may_not_see_it(
    two_user_library: TwoUserLibrary, hidden: str
) -> None:
    """AC-18: the title (`Video <id>`) and summary (`Summary of <id>.`) name the video."""
    assert found(two_user_library.first, q=hidden) == []


@pytest.mark.parametrize(
    "channel", [SECONDS_CHANNEL, UNFOLLOWED_CHANNEL], ids=["another-users", "nobody-follows"]
)
def test_ac18_filtering_by_a_channel_the_user_does_not_follow_is_answered_as_a_missing_one(
    two_user_library: TwoUserLibrary, channel: str
) -> None:
    """AC-18: the answer for an unfollowed channel is the answer for one that does not exist."""
    first = two_user_library.first

    answer = first.get("/search", params={"q": "Singapore", "channel": channel})
    missing = first.get("/search", params={"q": "Singapore", "channel": "UC" + "0" * 22})

    assert answer.status_code == missing.status_code == 200
    assert (
        answer.json() == missing.json() == {"query": "Singapore", "videos": [], "next_cursor": None}
    )


def test_ac18_counts_hold_only_what_the_user_may_see(two_user_library: TwoUserLibrary) -> None:
    """AC-18: the occurrence count is per video, and only for a video the user may see."""
    response = two_user_library.first.get("/search", params={"q": "AI."})

    (video,) = response.json()["videos"]
    assert video["youtube_video_id"] == SHARED.youtube_video_id
    assert video["occurrence_count"] == 2  # one in each of its two segments
    assert "total" not in response.json()


def test_ac18_pausing_a_subscription_hides_its_videos_and_resuming_shows_them(
    two_user_library: TwoUserLibrary,
) -> None:
    """AC-18 and OD-08: a paused subscription is not an active one."""
    first = two_user_library.first
    subscription = two_user_library.subscription(first, FIRSTS_CHANNEL)

    assert first.patch(f"/subscriptions/{subscription}", json={"enabled": False}).status_code == 200
    assert found(first, q="新加坡") == []
    assert found(first, q="新加坡", channel=FIRSTS_CHANNEL) == []

    assert first.patch(f"/subscriptions/{subscription}", json={"enabled": True}).status_code == 200
    assert found(first, q="新加坡") == [FIRSTS.youtube_video_id]


def test_ac18_another_users_pause_changes_nothing_for_this_user(
    two_user_library: TwoUserLibrary,
) -> None:
    first, second = two_user_library.first, two_user_library.second
    seconds_subscription = two_user_library.subscription(second, SHARED_CHANNEL)

    second.patch(f"/subscriptions/{seconds_subscription}", json={"enabled": False})

    assert found(first, q="Singapore") == [SHARED.youtube_video_id]
    assert found(second, q="Singapore") == [SECONDS.youtube_video_id]


def test_ac18_removing_a_subscription_hides_its_videos(two_user_library: TwoUserLibrary) -> None:
    first = two_user_library.first
    subscription = two_user_library.subscription(first, SHARED_CHANNEL)

    assert first.delete(f"/subscriptions/{subscription}").status_code == 204

    assert found(first, q="Singapore") == []
