"""A channel's uploads as far back as asked, from its YouTube tabs through yt-dlp.

The RSS feed lists only the latest uploads (FR-06), so for anything older
discovery walks the channel's Videos and Live tabs (and Shorts, when they are
included), newest first. A flat listing gives each video's ID, not its date,
so each listed video's details are read, and the walk stops at the first
video certainly published before the moment asked about. Streams that are
upcoming or live are passed over without a lookup: they are not processed now,
and a later run finds them once their recording is available (OD-09).

A lookup reads a video's page without YouTube's player code, which only a
download needs: yt-dlp runs that code in Deno, and with it a walk needs about
340 MiB of its worker's memory, without it about 45 MiB (measured 2026-12-09,
yt-dlp 2026.12.6; ADR-0005's amendment). Even so a walk is the heavy way to
list a channel, so a worker runs only a few at once and the others wait their
turn.

Only checked IDs leave this module, and only URLs built here from checked IDs
reach yt-dlp. Blocking: the walk runs in a thread.

The fields read are yt-dlp 2026.12.6's, read in its source
(`extractor/youtube/_tab.py`, `_video.py`). `tests/live/youtube_history_walk.py`
checks them, and the wording of a missing tab, against YouTube itself, by
hand, when yt-dlp changes.
"""

import asyncio
import threading
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from typing import Any, Protocol

import structlog
from yt_dlp import YoutubeDL
from yt_dlp.utils import YoutubeDLError

from n2watch.discovery.sources import (
    NOT_YET_PROCESSABLE,
    LiveStatus,
    SourceUnavailable,
    TooManyUploads,
    Upload,
    UploadList,
)
from n2watch.discovery.windows import Publication
from n2watch.download.failures import classify_youtube_error
from n2watch.download.video_ids import is_video_id, watch_url

logger = structlog.stdlib.get_logger(__name__)

CHANNEL_TABS = ("videos", "streams")
SHORTS_TAB = "shorts"

# yt-dlp's words for a channel without the tab asked for.
MISSING_TAB_MARKER = "does not have a"

_SHORTS_PREFIX = "https://www.youtube.com/shorts/"


class YouTubeClient(Protocol):
    """The part of yt-dlp's `YoutubeDL` used here; tests give a fake."""

    def __enter__(self) -> YouTubeClient: ...

    def __exit__(self, *exception: object) -> None: ...

    def extract_info(self, url: str, download: bool, process: bool) -> Mapping[str, Any]: ...


class YtDlpHistory:
    """The yt-dlp source."""

    def __init__(
        self,
        *,
        timeout_seconds: int,
        max_videos_per_tab: int,
        concurrent_walks: int,
        include_shorts: bool,
        client: Callable[[dict[str, Any]], YouTubeClient] = YoutubeDL,
    ) -> None:
        self._max_videos_per_tab = max_videos_per_tab
        self._walks = asyncio.Semaphore(concurrent_walks)
        self._tabs = (*CHANNEL_TABS, SHORTS_TAB) if include_shorts else CHANNEL_TABS
        self._client = client
        self._options: dict[str, Any] = {
            "skip_download": True,
            # Each tab's entries as IDs, fetched page by page as the walk goes on.
            "extract_flat": "in_playlist",
            # A video's date, length and stream status are in its page; the
            # player's code is not fetched or run for them (see the module's note).
            "extractor_args": {"youtube": {"player_skip": ["js"]}},
            "socket_timeout": timeout_seconds,
            # A failed walk fails the discovery job, which the queue retries.
            "retries": 0,
            "extractor_retries": 0,
            # A worker's user has no home folder to cache in.
            "cachedir": False,
            "quiet": True,
            "no_warnings": True,
            "logger": _Silent(),
        }

    async def uploads_since(self, youtube_channel_id: str, since: datetime) -> UploadList:
        stop = threading.Event()
        async with self._walks:
            try:
                uploads = await asyncio.to_thread(self._walk, youtube_channel_id, since, stop)
            finally:
                # Also when this coroutine is cancelled: the thread runs on, and
                # stops before its next request instead of walking on beside the
                # walk that takes its turn.
                stop.set()
        return UploadList(uploads, complete=True)

    def _walk(
        self, youtube_channel_id: str, since: datetime, stop: threading.Event
    ) -> list[Upload]:
        """The channel's uploads since the moment; once `stop` is set, a shorter list that nobody reads."""
        uploads: list[Upload] = []
        try:
            with self._client(self._options) as youtube:
                for tab in self._tabs:
                    if stop.is_set():
                        break
                    uploads.extend(self._walk_tab(youtube, youtube_channel_id, tab, since, stop))
        except YoutubeDLError as error:
            raise SourceUnavailable(f"yt-dlp could not list the channel: {error}") from None
        return uploads

    def _walk_tab(
        self,
        youtube: YouTubeClient,
        youtube_channel_id: str,
        tab: str,
        since: datetime,
        stop: threading.Event,
    ) -> list[Upload]:
        url = f"https://www.youtube.com/channel/{youtube_channel_id}/{tab}"
        try:
            listing = youtube.extract_info(url, download=False, process=False)
        except YoutubeDLError as error:
            if MISSING_TAB_MARKER in str(error):
                return []
            raise

        uploads = []
        for position, entry in enumerate(_entries(listing)):
            if position >= self._max_videos_per_tab:
                raise TooManyUploads(
                    f"more than {self._max_videos_per_tab} uploads in the {tab} tab since {since}"
                )
            video_id = entry.get("id")
            if not isinstance(video_id, str) or not is_video_id(video_id):
                continue
            if _live_status(entry.get("live_status")) in NOT_YET_PROCESSABLE:
                continue  # skipped by eligibility anyway: no need to look it up
            if stop.is_set():
                break
            is_short = tab == SHORTS_TAB or str(entry.get("url", "")).startswith(_SHORTS_PREFIX)
            upload = _details(youtube, video_id, is_short)
            if upload is None:
                continue
            if upload.publication.latest_possible < since:
                break  # newest first: everything after this is older still
            uploads.append(upload)
        return uploads


def _details(youtube: YouTubeClient, video_id: str, is_short: bool) -> Upload | None:
    """One video's details, or None for a video that YouTube will not show or that is not processed yet.

    Raises:
        SourceUnavailable: YouTube refused this server or this moment; or it
            showed the video without a publication date, so the video cannot
            be placed inside the window or before it, and leaving it out would
            claim a complete list that may lack it.
    """
    try:
        details = youtube.extract_info(watch_url(video_id), download=False, process=False)
    except YoutubeDLError as error:
        failure = classify_youtube_error(str(error))
        if failure.retryable:
            raise SourceUnavailable(f"YouTube refused a video's details: {failure}") from None
        logger.info("video passed over", youtube_video_id=video_id, reason=str(failure.reason))
        return None

    live_status = _live_status(details.get("live_status"))
    if live_status in NOT_YET_PROCESSABLE:
        return None  # the tab's list did not say so; a later run finds it (OD-09)
    publication = _publication(details)
    if publication is None:
        raise SourceUnavailable(f"YouTube gave no publication date for video {video_id}")
    title = details.get("title")
    duration = _number(details.get("duration"))
    return Upload(
        youtube_video_id=video_id,
        title=(title.strip() or None) if isinstance(title, str) else None,
        publication=publication,
        duration_seconds=round(duration) if duration is not None else None,
        is_short=is_short,
        live_status=live_status,
    )


def _publication(details: Mapping[str, Any]) -> Publication | None:
    """The exact time when YouTube gave one with its zone, else the date alone (ADR-0011)."""
    timestamp = _number(details.get("timestamp"))
    if timestamp is not None:
        return Publication.exact(datetime.fromtimestamp(timestamp, UTC))
    upload_date = details.get("upload_date")
    if isinstance(upload_date, str):
        try:
            return Publication.date_only(datetime.strptime(upload_date, "%Y%m%d").date())
        except ValueError:
            return None
    return None


def _entries(listing: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
    entries = listing.get("entries")
    if entries is None:
        return
    for entry in entries:
        if isinstance(entry, Mapping):
            yield entry


def _live_status(value: object) -> LiveStatus | None:
    """yt-dlp's live status, if it is one of those that matter here."""
    known = {status.value: status for status in LiveStatus}
    return known.get(value) if isinstance(value, str) else None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


class _Silent:
    """A logger for yt-dlp that drops its messages: failures arrive as exceptions."""

    def debug(self, message: str) -> None:
        pass

    def warning(self, message: str) -> None:
        pass

    def error(self, message: str) -> None:
        pass
