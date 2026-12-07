"""WI-009 C5: how the yt-dlp resolver reads yt-dlp's answers, with yt-dlp itself replaced.

Nothing here reaches YouTube. Whether YouTube's pages give yt-dlp these
fields and this wording is not verified (see channels/youtube.py).
"""

import asyncio
from typing import Any

import pytest
from yt_dlp.utils import DownloadError

from n2watch.channels import youtube
from n2watch.channels.links import ChannelPage
from n2watch.channels.youtube import (
    ChannelNotFound,
    FoundChannel,
    YouTubeUnavailable,
    YtDlpChannelResolver,
)

PAGE = ChannelPage("https://www.youtube.com/@examplechannel")
CHANNEL_ID = "UCabcdefghijklmnopqrstuv"


class FakeYoutubeDL:
    """Stands in for yt_dlp.YoutubeDL: answers with `answer`, or raises it."""

    answer: dict[str, Any] | Exception = {}
    calls: list[tuple[dict[str, Any], str, dict[str, Any]]] = []

    def __init__(self, options: dict[str, Any]) -> None:
        self.options = options

    def __enter__(self) -> FakeYoutubeDL:
        return self

    def __exit__(self, *exception: object) -> None:
        pass

    def extract_info(self, url: str, **options: Any) -> dict[str, Any]:
        FakeYoutubeDL.calls.append((self.options, url, options))
        if isinstance(FakeYoutubeDL.answer, Exception):
            raise FakeYoutubeDL.answer
        return FakeYoutubeDL.answer


@pytest.fixture(autouse=True)
def fake_yt_dlp(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeYoutubeDL.calls = []
    monkeypatch.setattr(youtube, "YoutubeDL", FakeYoutubeDL)


def resolve(answer: dict[str, Any] | Exception) -> FoundChannel:
    FakeYoutubeDL.answer = answer
    return asyncio.run(YtDlpChannelResolver(timeout_seconds=7).resolve(PAGE))


def test_the_page_is_read_without_downloading_and_its_channel_id_and_name_returned() -> None:
    found = resolve({"channel_id": CHANNEL_ID, "channel": " Example Channel "})

    assert found == FoundChannel(CHANNEL_ID, "Example Channel")
    [(options, url, call)] = FakeYoutubeDL.calls
    assert url == PAGE.url
    assert call == {"download": False, "process": False}
    assert options["skip_download"] is True
    assert options["playlist_items"] == "0"
    assert options["socket_timeout"] == 7


def test_a_channel_without_a_name_is_found_without_one() -> None:
    assert resolve({"channel_id": CHANNEL_ID}) == FoundChannel(CHANNEL_ID, None)


@pytest.mark.parametrize(
    "answer", [{}, {"channel_id": "UCtooshort"}, {"channel_id": 12}, {"id": CHANNEL_ID}]
)
def test_an_answer_without_a_valid_channel_id_is_not_trusted(answer: dict[str, Any]) -> None:
    with pytest.raises(YouTubeUnavailable):
        resolve(answer)


@pytest.mark.parametrize(
    "reason",
    [
        "ERROR: [youtube:tab] @nobody: This channel does not exist.",
        "ERROR: [youtube:tab] nobody: Unable to download API page: HTTP Error 404: Not Found",
    ],
)
def test_a_page_youtube_does_not_have_is_not_found(reason: str) -> None:
    with pytest.raises(ChannelNotFound):
        resolve(DownloadError(reason))


def test_any_other_failure_is_youtube_being_unavailable() -> None:
    with pytest.raises(YouTubeUnavailable):
        resolve(DownloadError("ERROR: Sign in to confirm you're not a bot"))
