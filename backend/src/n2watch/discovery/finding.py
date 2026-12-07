"""Which of a channel's uploads a sync run discovers: asking the sources, and the eligibility rules.

No transaction is open while the sources are asked (they wait on YouTube).
"""

from collections.abc import Sequence

import structlog

from n2watch.discovery.sources import LiveStatus, SourceUnavailable, Upload, UploadSource
from n2watch.discovery.windows import SyncWindow, may_be_in_window

logger = structlog.stdlib.get_logger(__name__)

# Streams that have not ended, or have no normal recording yet, are not
# processed now; a later run finds them once they have one (OD-09).
NOT_YET_PROCESSABLE = (LiveStatus.UPCOMING, LiveStatus.LIVE, LiveStatus.POST_LIVE)


async def find_uploads(
    sources: Sequence[UploadSource],
    youtube_channel_id: str,
    window: SyncWindow,
    *,
    include_shorts: bool,
) -> list[Upload]:
    """The channel's eligible uploads in the window.

    The sources are asked in order until one gives a list that reaches back to
    the window's start: the RSS feed first, yt-dlp when the feed is too short
    or fails. An upload listed by several sources is taken from the first.

    Raises:
        SourceUnavailable: no source could give a complete list; it names each source's reason.
    """
    found: dict[str, Upload] = {}
    reasons: list[str] = []
    for source in sources:
        source_name = type(source).__name__
        try:
            listing = await source.uploads_since(youtube_channel_id, window.start)
        except SourceUnavailable as failure:
            logger.warning("upload source failed", source=source_name, reason=str(failure))
            reasons.append(f"{source_name}: {failure}")
            continue
        for upload in listing.uploads:
            found.setdefault(upload.youtube_video_id, upload)
        if listing.complete:
            return [
                upload
                for upload in found.values()
                if is_eligible(upload, window, include_shorts=include_shorts)
            ]
        reasons.append(f"{source_name}: its list does not reach back to the window's start")
    raise SourceUnavailable("; ".join(reasons))


def is_eligible(upload: Upload, window: SyncWindow, *, include_shorts: bool) -> bool:
    """Whether a run with this window discovers the upload (FR-04, FR-06, OD-09, ADR-0011)."""
    if not may_be_in_window(upload.publication, window):
        return False
    if upload.is_short and not include_shorts:
        return False
    return upload.live_status not in NOT_YET_PROCESSABLE
