"""Finding a channel on YouTube from a page that names it: the seam between N2Watch and yt-dlp.

`ChannelResolver` is what the service asks; `YtDlpChannelResolver` asks
YouTube through yt-dlp, and tests give a fake. Only a page address built by
`links.py` reaches yt-dlp, and only a checked channel ID comes back.

The yt-dlp side has not been run against YouTube (WI-009): the fields it reads
and the wording of "not found" are yt-dlp's documented behaviour, not observed.
"""

import asyncio
from dataclasses import dataclass
from typing import Any, Protocol

import structlog
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from n2watch.channels.links import ChannelPage, is_channel_id

logger = structlog.stdlib.get_logger(__name__)

# How yt-dlp words a page YouTube does not have.
NOT_FOUND_REASONS = ("does not exist", "HTTP Error 404")
# Each lookup holds a thread while it waits on YouTube; a burst of them must
# not take every thread the API has.
MAX_LOOKUPS_AT_ONCE = 4


@dataclass(frozen=True)
class FoundChannel:
    youtube_channel_id: str
    name: str | None


class ChannelNotFound(Exception):
    """YouTube has no channel at that page."""


class YouTubeUnavailable(Exception):
    """YouTube could not be asked, or its answer was not understood; later may work."""


class ChannelResolver(Protocol):
    async def resolve(self, page: ChannelPage) -> FoundChannel:
        """Find the channel that a YouTube page belongs to.

        Raises:
            ChannelNotFound: YouTube has no channel there.
            YouTubeUnavailable: the question could not be answered now.
        """
        ...


class YtDlpChannelResolver:
    def __init__(self, timeout_seconds: int) -> None:
        self._options: dict[str, Any] = {
            # The page's details only: no download, no list of its videos.
            "skip_download": True,
            "extract_flat": True,
            "noplaylist": True,
            # Without it, a channel page with Live or Shorts tabs is fetched
            # once per tab (yt-dlp's extractor/youtube/_tab.py); "0" asks for
            # the first page only. Read in the source, not yet seen against YouTube.
            "playlist_items": "0",
            "socket_timeout": timeout_seconds,
            "retries": 0,
            "extractor_retries": 0,
            # The API's user has no home folder to cache in.
            "cachedir": False,
            "quiet": True,
            "no_warnings": True,
            "logger": _Silent(),
        }
        self._running = asyncio.Semaphore(MAX_LOOKUPS_AT_ONCE)

    async def resolve(self, page: ChannelPage) -> FoundChannel:
        async with self._running:
            details = await asyncio.to_thread(self._page_details, page.url)
        channel_id = details.get("channel_id")
        if not isinstance(channel_id, str) or not is_channel_id(channel_id):
            logger.warning("youtube gave no channel id", page=page.url)
            raise YouTubeUnavailable
        name = details.get("channel") or details.get("uploader")
        return FoundChannel(channel_id, name.strip() if isinstance(name, str) else None)

    def _page_details(self, url: str) -> dict[str, Any]:
        try:
            with YoutubeDL(self._options) as youtube:
                # process=False: read the page, without following it to the videos.
                details: dict[str, Any] = youtube.extract_info(url, download=False, process=False)
        except DownloadError as error:
            if any(reason in str(error) for reason in NOT_FOUND_REASONS):
                raise ChannelNotFound from None
            logger.warning("youtube lookup failed", page=url, reason=str(error))
            raise YouTubeUnavailable from None
        return details


class _Silent:
    """A logger for yt-dlp that drops its messages: failures arrive as exceptions."""

    def debug(self, message: str) -> None:
        pass

    def warning(self, message: str) -> None:
        pass

    def error(self, message: str) -> None:
        pass
