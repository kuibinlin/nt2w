"""The checks on a video's details that decide, before any download, whether it is processed.

Spec section 19.8, OD-09 (live and upcoming are skipped, finished recordings
taken) and ADR-0007 (a language label other than English or Chinese is
skipped; a missing label never is).
"""

from dataclasses import dataclass

from n2watch.download.failures import DownloadFailed, FailureReason

# yt-dlp's live_status values for a stream that is not yet a normal recording.
# post_live has ended but its recording is still being processed.
_LIVE_STATUSES = frozenset({"is_live", "post_live"})
_UPCOMING_STATUS = "is_upcoming"

# yt-dlp's availability values for a video that only some accounts may watch.
_RESTRICTED_AVAILABILITY = {
    "private": FailureReason.PRIVATE,
    "premium_only": FailureReason.MEMBERS_ONLY,
    "subscriber_only": FailureReason.MEMBERS_ONLY,
    "needs_auth": FailureReason.SIGN_IN_REQUIRED,
}

# Primary language subtags, before any script or region (zh-Hans, zh-TW, en-GB).
_ACCEPTED_LANGUAGES = frozenset({"en", "zh", "cmn"})


@dataclass(frozen=True)
class VideoDetails:
    """What YouTube says about a video, as far as the checks need it."""

    live_status: str | None
    """yt-dlp's value: not_live, is_live, is_upcoming, was_live or post_live; None if not given."""
    duration_seconds: float | None
    availability: str | None
    """yt-dlp's value: public, unlisted, private, premium_only, subscriber_only or needs_auth."""
    language: str | None
    """The spoken language as YouTube labels it, such as "en" or "zh-Hans"; often missing."""


def check_before_download(details: VideoDetails, max_duration_seconds: int) -> None:
    """Refuse a video the pipeline must not download.

    Raises:
        DownloadFailed: with a permanent reason, the first check that failed.
    """
    if details.live_status in _LIVE_STATUSES:
        raise DownloadFailed(FailureReason.LIVE, details.live_status)
    if details.live_status == _UPCOMING_STATUS:
        raise DownloadFailed(FailureReason.UPCOMING)

    restricted = _RESTRICTED_AVAILABILITY.get(details.availability or "")
    if restricted is not None:
        raise DownloadFailed(restricted, f"availability {details.availability}")

    if details.language and _primary_subtag(details.language) not in _ACCEPTED_LANGUAGES:
        raise DownloadFailed(FailureReason.UNSUPPORTED_LANGUAGE, f"labelled {details.language}")

    if details.duration_seconds is None:
        raise DownloadFailed(FailureReason.UNKNOWN_DURATION)
    if details.duration_seconds > max_duration_seconds:
        raise DownloadFailed(
            FailureReason.TOO_LONG,
            f"{details.duration_seconds:.0f} s, limit {max_duration_seconds} s",
        )


def _primary_subtag(language: str) -> str:
    return language.lower().replace("_", "-").split("-")[0]
