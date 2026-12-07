"""WI-020: GET /api/search, as the Search page calls it (spec section 11)."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from n2watch.search.service import MAX_QUERY_CHARACTERS
from tests.integration.conftest import TwoUsers
from tests.integration.search.conftest import Library


@pytest.fixture
def library(migrated_database_url: str, two_users: TwoUsers) -> Library:
    """Searched through the API by the first of the two users."""
    return Library(migrated_database_url, two_users.first.id)


def test_the_results_carry_places_with_playback_links_and_highlighted_runs(
    library: Library, two_users: TwoUsers
) -> None:
    """AC-14 through the API: the link starts 3 s before the first segment the phrase touches."""

    async def build() -> None:
        channel = await library.add_channel("AI Technology")
        await library.add_video(
            channel,
            title="AI in Southeast Asia",
            transcript=[f"Part {n}." for n in range(15)] + ["We met at AI", "Singapore today."],
        )

    asyncio.run(build())

    response = two_users.first.get("/search", params={"q": "  AI Singapore "})

    assert response.status_code == 200
    body = response.json()
    assert body["query"] == "AI Singapore"
    assert body["next_cursor"] is None
    (video,) = body["videos"]
    assert video["channel"]["name"] == "AI Technology"
    assert video["occurrence_count"] == 1
    (place,) = video["places"]
    assert place["segment_index"] == 15
    assert place["start_ms"] == 150_000
    assert place["playback_url"] == f"{video['youtube_url']}&t=147s"
    assert place["text"] == [
        {"text": "We met at ", "highlighted": False},
        {"text": "AI Singapore", "highlighted": True},
        {"text": " today.", "highlighted": False},
    ]


def test_pages_follow_one_another_with_the_cursor(library: Library, two_users: TwoUsers) -> None:
    async def build() -> None:
        channel = await library.add_channel()
        for n in range(5):
            await library.add_video(channel, title=f"sing {n}")

    asyncio.run(build())

    first = two_users.first.get("/search", params={"q": "sing", "limit": 3}).json()
    second = two_users.first.get(
        "/search", params={"q": "sing", "limit": 3, "cursor": first["next_cursor"]}
    ).json()

    assert len(first["videos"]) == 3
    assert len(second["videos"]) == 2
    assert second["next_cursor"] is None
    seen = [v["youtube_video_id"] for v in first["videos"] + second["videos"]]
    assert len(set(seen)) == 5


@pytest.mark.parametrize(
    "params",
    [
        {"q": ""},
        {"q": "   "},
        {"q": "a" * (MAX_QUERY_CHARACTERS + 1)},
        {"q": "sing", "from": "2026-12-07", "to": "2026-12-01"},
        {"q": "sing", "from": "not a date"},
        {"q": "sing", "limit": 0},
        {"q": "sing\x00"},
        {"q": "sing", "channel": "UC\x00"},
        {"q": "sing", "channel": "UC%example"},
        {"q": "sing", "from": "0001-01-01"},
        {"q": "sing", "to": "9999-12-31"},
    ],
    ids=[
        "empty",
        "whitespace",
        "too-long",
        "dates-reversed",
        "bad-date",
        "zero-limit",
        "nul-in-query",
        "nul-in-channel",
        "not-a-channel-id",
        "date-before-youtube",
        "date-at-the-calendars-end",
    ],
)
def test_c1_a_search_that_cannot_be_run_is_refused(
    two_users: TwoUsers, params: dict[str, str | int]
) -> None:
    """C1: refused before the library is read."""
    response = two_users.first.get("/search", params=params)

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"


def test_a_search_with_no_query_parameter_is_refused(two_users: TwoUsers) -> None:
    assert two_users.first.get("/search").status_code == 422


def test_a_made_up_cursor_is_refused(two_users: TwoUsers) -> None:
    response = two_users.first.get("/search", params={"q": "sing", "cursor": "not-a-cursor"})

    assert response.status_code == 400


def test_searching_needs_a_session(api_client: TestClient) -> None:
    assert api_client.get("/search", params={"q": "sing"}).status_code == 401
