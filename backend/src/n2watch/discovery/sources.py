"""The seam between discovery and YouTube: a source lists a channel's uploads since a moment.

Two sources implement it: the RSS feed (`feed.py`), quick and exact but only
for the latest uploads, and yt-dlp (`history.py`), which walks back as far as
asked. Discovery asks them in that order and stops at the first whose list
reaches back far enough (FR-06).
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from n2watch.discovery.windows import Publication


class LiveStatus(StrEnum):
    """What a source says about a livestream or premiere (yt-dlp's words)."""

    UPCOMING = "is_upcoming"
    LIVE = "is_live"
    POST_LIVE = "post_live"
    """Ended, but not yet a normal recording."""
    WAS_LIVE = "was_live"
    """A finished stream whose recording can be watched."""


@dataclass(frozen=True)
class Upload:
    """One upload as a source lists it. Text in it is YouTube's: untrusted."""

    youtube_video_id: str
    title: str | None
    publication: Publication
    duration_seconds: int | None = None
    is_short: bool = False
    live_status: LiveStatus | None = None
    """None when the upload is not a stream, or the source does not say (RSS never does)."""


@dataclass(frozen=True)
class UploadList:
    uploads: list[Upload]
    complete: bool
    """True when every upload published since the asked moment is in the list."""


class SourceUnavailable(Exception):
    """YouTube could not be asked, or answered something unreadable; trying later may work."""


class UploadSource(Protocol):
    async def uploads_since(self, youtube_channel_id: str, since: datetime) -> UploadList:
        """The channel's uploads that may have been published at or after `since`.

        Raises:
            SourceUnavailable: the list could not be read now.
        """
        ...
