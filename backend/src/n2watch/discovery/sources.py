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


# Streams that have not ended, or have no normal recording yet, are not
# processed now; a later run finds them once they have one (OD-09).
NOT_YET_PROCESSABLE = (LiveStatus.UPCOMING, LiveStatus.LIVE, LiveStatus.POST_LIVE)


@dataclass(frozen=True)
class Upload:
    """One upload as a source lists it. Text in it is YouTube's: untrusted."""

    youtube_video_id: str
    title: str | None
    publication: Publication
    duration_seconds: int | None = None
    is_short: bool = False
    live_status: LiveStatus | None = None
    """None when the upload is not a stream, or the source does not say.

    The RSS feed never says, so a scheduled stream it lists is saved and
    queued like any upload; the processing stage must treat "not yet
    available" as worth retrying later (WI-015 follow-up for M3 slice 7).
    """


@dataclass(frozen=True)
class UploadList:
    uploads: list[Upload]
    complete: bool
    """True when every upload published since the asked moment is in the list."""


class SourceUnavailable(Exception):
    """YouTube could not be asked, or answered something unreadable; trying later may work."""


class TooManyUploads(Exception):
    """The window holds more uploads than a source will list; asking again cannot help."""


class UploadSource(Protocol):
    async def uploads_since(self, youtube_channel_id: str, since: datetime) -> UploadList:
        """The channel's uploads that may have been published at or after `since`.

        Raises:
            SourceUnavailable: the list could not be read now.
            TooManyUploads: the list is longer than the source will walk.
        """
        ...
