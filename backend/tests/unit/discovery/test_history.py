"""WI-015 C2: the yt-dlp source walks a channel's tabs newest first and stops before the window.

yt-dlp is replaced at its edge by a fake `YoutubeDL` that answers with the
shapes yt-dlp 2026.12.6 returns (read in `extractor/youtube/_tab.py` and
`_video.py`): a tab is a playlist whose entries are flat URL results; a
video's details carry `timestamp`, `upload_date`, `title`, `duration` and
`live_status`. All IDs and values are synthetic. The same walk against YouTube
itself: `tests/live/youtube_history_walk.py`, run by hand.
"""

import asyncio
import threading
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, date, datetime
from typing import Any

import pytest
from yt_dlp.utils import DownloadError, ExtractorError

from n2watch.discovery.history import YouTubeClient, YtDlpHistory
from n2watch.discovery.sources import LiveStatus, SourceUnavailable, TooManyUploads

CHANNEL_ID = "UCtestchannel0000000000a"
TAB_URL = f"https://www.youtube.com/channel/{CHANNEL_ID}/"
SINCE = datetime(2026, 12, 4, 16, 0, tzinfo=UTC)


def flat(video_id: str, **fields: Any) -> dict[str, Any]:
    return {
        "_type": "url",
        "ie_key": "Youtube",
        "id": video_id,
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "title": "Listed title",
        **fields,
    }


def details(video_id: str, published: datetime | None = None, **fields: Any) -> dict[str, Any]:
    timed: dict[str, Any] = {}
    if published is not None:
        timed = {"timestamp": published.timestamp(), "upload_date": published.strftime("%Y%m%d")}
    return {
        "id": video_id,
        "title": f"Video {video_id}",
        "duration": 754.0,
        "live_status": "not_live",
        **timed,
        **fields,
    }


class FakeYouTube:
    """yt-dlp's `YoutubeDL`, answering from what a test gives it, and recording what was asked."""

    def __init__(
        self,
        tabs: Mapping[str, list[dict[str, Any]] | Exception],
        videos: Mapping[str, dict[str, Any] | Exception],
        *,
        answers_after: threading.Event | None = None,
    ) -> None:
        self.tabs = tabs
        self.videos = videos
        self.answers_after = answers_after
        self.waiting = threading.Event()
        self.asked: list[str] = []
        self.entries_read: list[str] = []
        self.options: dict[str, Any] = {}

    def __call__(self, options: dict[str, Any]) -> YouTubeClient:
        self.options = options
        return self

    def __enter__(self) -> YouTubeClient:
        return self

    def __exit__(self, *exception: object) -> None:
        pass

    def extract_info(self, url: str, download: bool, process: bool) -> Mapping[str, Any]:
        assert not download and not process
        if self.answers_after is not None:
            self.waiting.set()
            self.answers_after.wait()
        self.asked.append(url)
        if url.startswith(TAB_URL):
            tab = self.tabs.get(url.removeprefix(TAB_URL))
            if tab is None:
                raise DownloadError(
                    f"ERROR: [youtube:tab] {CHANNEL_ID}: This channel does not have a {url.rsplit('/', 1)[1]} tab"
                )
            if isinstance(tab, Exception):
                raise tab
            return {"_type": "playlist", "id": CHANNEL_ID, "entries": self._lazily(tab)}
        video_id = url.removeprefix("https://www.youtube.com/watch?v=")
        answer = self.videos[video_id]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def _lazily(self, entries: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
        for listed in entries:
            self.entries_read.append(str(listed.get("id")))
            yield listed


def history(
    youtube: FakeYouTube,
    *,
    include_shorts: bool = False,
    limit: int = 50,
    concurrent_walks: int = 2,
) -> YtDlpHistory:
    return YtDlpHistory(
        timeout_seconds=10,
        max_videos_per_tab=limit,
        concurrent_walks=concurrent_walks,
        include_shorts=include_shorts,
        client=youtube,
    )


def at(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 12, day, hour, 0, tzinfo=UTC)


async def test_c2_the_walk_stops_at_the_first_video_published_before_the_window() -> None:
    youtube = FakeYouTube(
        tabs={
            "videos": [
                flat("AAAAAAAAAAA"),
                flat("BBBBBBBBBBB"),
                flat("CCCCCCCCCCC"),
                flat("DDDDDDDDDDD"),
            ]
        },
        videos={
            "AAAAAAAAAAA": details("AAAAAAAAAAA", at(7)),
            "BBBBBBBBBBB": details("BBBBBBBBBBB", at(5)),
            "CCCCCCCCCCC": details("CCCCCCCCCCC", at(3)),
        },
    )

    listing = await history(youtube).uploads_since(CHANNEL_ID, SINCE)

    assert [upload.youtube_video_id for upload in listing.uploads] == ["AAAAAAAAAAA", "BBBBBBBBBBB"]
    assert listing.complete
    assert "DDDDDDDDDDD" not in youtube.entries_read  # the next page is never fetched
    first = listing.uploads[0]
    assert (first.title, first.duration_seconds) == ("Video AAAAAAAAAAA", 754)
    assert first.publication.published_at == at(7)


async def test_c2_the_videos_and_live_tabs_are_walked_and_a_missing_tab_is_empty() -> None:
    youtube = FakeYouTube(
        tabs={"videos": [flat("AAAAAAAAAAA")]},
        videos={"AAAAAAAAAAA": details("AAAAAAAAAAA", at(6))},
    )

    listing = await history(youtube).uploads_since(CHANNEL_ID, SINCE)

    assert [upload.youtube_video_id for upload in listing.uploads] == ["AAAAAAAAAAA"]
    assert f"{TAB_URL}streams" in youtube.asked
    assert f"{TAB_URL}shorts" not in youtube.asked


async def test_c2_a_finished_stream_is_listed_with_its_status() -> None:
    youtube = FakeYouTube(
        tabs={"streams": [flat("AAAAAAAAAAA", live_status="was_live")]},
        videos={"AAAAAAAAAAA": details("AAAAAAAAAAA", at(6), live_status="was_live")},
    )

    [stream] = (await history(youtube).uploads_since(CHANNEL_ID, SINCE)).uploads

    assert stream.live_status is LiveStatus.WAS_LIVE


async def test_c2_upcoming_live_and_unrecorded_streams_are_passed_over_without_a_lookup() -> None:
    youtube = FakeYouTube(
        tabs={
            "streams": [
                flat("AAAAAAAAAAA", live_status="is_upcoming", release_timestamp=at(9).timestamp()),
                flat("BBBBBBBBBBB", live_status="is_live"),
                flat("DDDDDDDDDDD", live_status="post_live"),
                flat("CCCCCCCCCCC", live_status="was_live"),
            ]
        },
        videos={"CCCCCCCCCCC": details("CCCCCCCCCCC", at(6), live_status="was_live")},
    )

    listing = await history(youtube).uploads_since(CHANNEL_ID, SINCE)

    assert [upload.youtube_video_id for upload in listing.uploads] == ["CCCCCCCCCCC"]
    assert not any(
        skipped in url for url in youtube.asked for skipped in ("AAAAA", "BBBBB", "DDDDD")
    )


async def test_c2_shorts_come_from_their_tab_only_when_included() -> None:
    youtube = FakeYouTube(
        tabs={
            "videos": [flat("AAAAAAAAAAA", url="https://www.youtube.com/shorts/AAAAAAAAAAA")],
            "shorts": [flat("BBBBBBBBBBB", url="https://www.youtube.com/shorts/BBBBBBBBBBB")],
        },
        videos={
            "AAAAAAAAAAA": details("AAAAAAAAAAA", at(6)),
            "BBBBBBBBBBB": details("BBBBBBBBBBB", at(6)),
        },
    )

    without = await history(youtube).uploads_since(CHANNEL_ID, SINCE)
    with_shorts = await history(youtube, include_shorts=True).uploads_since(CHANNEL_ID, SINCE)

    assert [(u.youtube_video_id, u.is_short) for u in without.uploads] == [("AAAAAAAAAAA", True)]
    assert [(u.youtube_video_id, u.is_short) for u in with_shorts.uploads] == [
        ("AAAAAAAAAAA", True),
        ("BBBBBBBBBBB", True),
    ]


async def test_c2_a_date_only_video_keeps_its_date_and_no_time() -> None:
    youtube = FakeYouTube(
        tabs={"videos": [flat("AAAAAAAAAAA"), flat("BBBBBBBBBBB")]},
        videos={
            "AAAAAAAAAAA": details("AAAAAAAAAAA", upload_date="20261204"),
            # 2 Dec cannot be in a window starting 4 Dec 16:00Z, in any time zone: the walk stops.
            "BBBBBBBBBBB": details("BBBBBBBBBBB", upload_date="20261202"),
        },
    )

    [upload] = (await history(youtube).uploads_since(CHANNEL_ID, SINCE)).uploads

    assert upload.publication.published_at is None
    assert upload.publication.publication_date == date(2026, 12, 4)


async def test_c2_a_video_youtube_will_not_show_is_passed_over() -> None:
    youtube = FakeYouTube(
        tabs={"videos": [flat("AAAAAAAAAAA"), flat("CCCCCCCCCCC")]},
        videos={
            "AAAAAAAAAAA": DownloadError(
                "ERROR: [youtube] AAAAAAAAAAA: Join this channel to get access to members-only content"
            ),
            "CCCCCCCCCCC": details("CCCCCCCCCCC", at(6)),
        },
    )

    listing = await history(youtube).uploads_since(CHANNEL_ID, SINCE)

    assert [upload.youtube_video_id for upload in listing.uploads] == ["CCCCCCCCCCC"]


async def test_a_video_shown_without_its_date_fails_the_walk_rather_than_be_left_out() -> None:
    """Passing it over would report a complete list that may lack a video of the window."""
    youtube = FakeYouTube(
        tabs={"videos": [flat("AAAAAAAAAAA"), flat("BBBBBBBBBBB")]},
        videos={
            "AAAAAAAAAAA": details("AAAAAAAAAAA", at(6)),
            "BBBBBBBBBBB": details("BBBBBBBBBBB"),  # no timestamp, no date
        },
    )

    with pytest.raises(SourceUnavailable, match="no publication date for video BBBBBBBBBBB"):
        await history(youtube).uploads_since(CHANNEL_ID, SINCE)


@pytest.mark.parametrize("live_status", ["is_upcoming", "is_live", "post_live"])
async def test_a_stream_the_tab_did_not_mark_as_unfinished_is_passed_over_dated_or_not(
    live_status: str,
) -> None:
    youtube = FakeYouTube(
        tabs={"videos": [flat("AAAAAAAAAAA"), flat("BBBBBBBBBBB"), flat("CCCCCCCCCCC")]},
        videos={
            "AAAAAAAAAAA": details("AAAAAAAAAAA", live_status=live_status),
            "BBBBBBBBBBB": details("BBBBBBBBBBB", at(7), live_status=live_status),
            "CCCCCCCCCCC": details("CCCCCCCCCCC", at(6)),
        },
    )

    listing = await history(youtube).uploads_since(CHANNEL_ID, SINCE)

    assert [upload.youtube_video_id for upload in listing.uploads] == ["CCCCCCCCCCC"]


@pytest.mark.parametrize(
    "refusal",
    [
        "Sign in to confirm you’re not a bot",
        "Video unavailable. This content isn't available, try again later.",
    ],
)
async def test_c2_youtube_refusing_this_server_fails_the_walk(refusal: str) -> None:
    youtube = FakeYouTube(
        tabs={"videos": [flat("AAAAAAAAAAA")]},
        videos={"AAAAAAAAAAA": DownloadError(f"ERROR: [youtube] AAAAAAAAAAA: {refusal}")},
    )

    with pytest.raises(SourceUnavailable):
        await history(youtube).uploads_since(CHANNEL_ID, SINCE)


@pytest.mark.parametrize(
    "failure",
    [DownloadError("ERROR: [youtube:tab] HTTP Error 500"), ExtractorError("page 2 failed")],
)
async def test_c2_a_listing_that_fails_fails_the_walk(failure: Exception) -> None:
    youtube = FakeYouTube(tabs={"videos": failure}, videos={})

    with pytest.raises(SourceUnavailable):
        await history(youtube).uploads_since(CHANNEL_ID, SINCE)


async def test_c2_a_walk_longer_than_its_limit_fails_rather_than_claim_a_complete_list() -> None:
    youtube = FakeYouTube(
        tabs={"videos": [flat(f"AAAAAAAAAA{n}") for n in range(5)]},
        videos={f"AAAAAAAAAA{n}": details(f"AAAAAAAAAA{n}", at(7)) for n in range(5)},
    )

    with pytest.raises(TooManyUploads):
        await history(youtube, limit=3).uploads_since(CHANNEL_ID, SINCE)


async def test_c2_only_checked_ids_reach_yt_dlp_as_urls_built_here() -> None:
    youtube = FakeYouTube(
        tabs={
            "videos": [
                flat("not an id"),
                flat("AAAAAAAAAA/"),
                {"title": "no id"},
                flat("AAAAAAAAAAA"),
            ]
        },
        videos={"AAAAAAAAAAA": details("AAAAAAAAAAA", at(6))},
    )

    listing = await history(youtube).uploads_since(CHANNEL_ID, SINCE)

    assert [upload.youtube_video_id for upload in listing.uploads] == ["AAAAAAAAAAA"]
    video_urls = [url for url in youtube.asked if "watch?v=" in url]
    assert video_urls == ["https://www.youtube.com/watch?v=AAAAAAAAAAA"]
    assert youtube.options["extract_flat"] == "in_playlist"


async def test_a_lookup_does_not_load_youtubes_player() -> None:
    """The player's code is run in Deno, at several times a worker's memory, for nothing read here."""
    youtube = FakeYouTube(tabs={}, videos={})

    await history(youtube).uploads_since(CHANNEL_ID, SINCE)

    assert youtube.options["extractor_args"] == {"youtube": {"player_skip": ["js"]}}


class CountingThreads(ThreadPoolExecutor):
    """The event loop's threads, counting the walks handed to them at the moment each is."""

    def __init__(self) -> None:
        super().__init__()
        self.walks_started = 0

    def submit[**P, T](self, fn: Callable[P, T], /, *args: P.args, **kwargs: P.kwargs) -> Future[T]:
        self.walks_started += 1
        return super().submit(fn, *args, **kwargs)


async def test_walks_beyond_the_limit_wait_for_one_to_end() -> None:
    threads = CountingThreads()
    asyncio.get_running_loop().set_default_executor(threads)
    youtube_answers = threading.Event()
    youtube = FakeYouTube(
        tabs={"videos": [flat("AAAAAAAAAAA")]},
        videos={"AAAAAAAAAAA": details("AAAAAAAAAAA", at(6))},
        answers_after=youtube_answers,
    )
    source = history(youtube, concurrent_walks=2)

    try:
        walks = [asyncio.create_task(source.uploads_since(CHANNEL_ID, SINCE)) for _ in range(3)]
        # Each task runs until it waits: for its thread's result, or for its turn.
        await asyncio.sleep(0)
        started_while_youtube_was_silent = threads.walks_started
    finally:
        youtube_answers.set()
    listings = await asyncio.gather(*walks)

    assert started_while_youtube_was_silent == 2
    assert threads.walks_started == 3
    assert all(len(listing.uploads) == 1 for listing in listings)


async def test_a_cancelled_walk_stops_before_its_next_request() -> None:
    """Its thread cannot be cancelled; left to finish, it would walk on beside the walk that takes its turn."""
    threads = ThreadPoolExecutor()
    asyncio.get_running_loop().set_default_executor(threads)
    youtube_answers = threading.Event()
    youtube = FakeYouTube(
        tabs={
            "videos": [flat("AAAAAAAAAAA"), flat("BBBBBBBBBBB")],
            "streams": [flat("CCCCCCCCCCC", live_status="was_live")],
        },
        videos={
            "AAAAAAAAAAA": details("AAAAAAAAAAA", at(7)),
            "BBBBBBBBBBB": details("BBBBBBBBBBB", at(6)),
            "CCCCCCCCCCC": details("CCCCCCCCCCC", at(6), live_status="was_live"),
        },
        answers_after=youtube_answers,
    )
    walk = asyncio.create_task(history(youtube).uploads_since(CHANNEL_ID, SINCE))
    await asyncio.to_thread(youtube.waiting.wait)  # the walk has asked for the Videos tab

    walk.cancel()
    with pytest.raises(asyncio.CancelledError):
        await walk
    youtube_answers.set()
    threads.shutdown(wait=True)  # the walk's thread has ended

    assert youtube.asked == [f"{TAB_URL}videos"]
