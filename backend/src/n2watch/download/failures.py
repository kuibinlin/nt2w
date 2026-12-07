"""Why a download did not happen, whether trying again could help, and what a user may be told.

Spec section 17.3: permanent failures are not retried; transient ones are,
a bounded number of times, by the queue. Section 19.9: users see only
messages written for them; everything else becomes a generic message, with
the details in the logs.
"""

from enum import StrEnum


class FailureReason(StrEnum):
    # Refused on the video's details, before any download (section 19.8).
    INVALID_VIDEO_ID = "invalid_video_id"
    LIVE = "live"
    UPCOMING = "upcoming"
    TOO_LONG = "too_long"
    UNKNOWN_DURATION = "unknown_duration"
    UNSUPPORTED_LANGUAGE = "unsupported_language"
    # Refused by YouTube: about the video itself.
    PRIVATE = "private"
    SIGN_IN_REQUIRED = "sign_in_required"
    MEMBERS_ONLY = "members_only"
    UNAVAILABLE = "unavailable"
    # About this server or this moment: trying again may work.
    BLOCKED_AS_BOT = "blocked_as_bot"
    DOWNLOAD_FAILED = "download_failed"
    CONVERSION_FAILED = "conversion_failed"


RETRYABLE_REASONS = frozenset(
    {FailureReason.BLOCKED_AS_BOT, FailureReason.DOWNLOAD_FAILED, FailureReason.CONVERSION_FAILED}
)

GENERIC_MESSAGE = "Something went wrong while fetching this video's audio. It will be tried again."

# Only for reasons that are about the video, so the message is true for every user who sees it.
_MESSAGES_FOR_USERS = {
    FailureReason.INVALID_VIDEO_ID: "This is not a YouTube video ID.",
    FailureReason.LIVE: "This is a live stream. It is processed once its recording is available.",
    FailureReason.UPCOMING: "This stream has not started. It is processed once its recording is available.",
    FailureReason.TOO_LONG: "This video is longer than this N2Watch processes.",
    FailureReason.UNKNOWN_DURATION: "YouTube does not say how long this video is, so it is not processed.",
    FailureReason.UNSUPPORTED_LANGUAGE: (
        "YouTube labels this video as neither English nor Chinese, so it is not processed."
    ),
    FailureReason.PRIVATE: "This video is private.",
    FailureReason.SIGN_IN_REQUIRED: (
        "YouTube asks for a signed-in account to watch this video, for example because of its age rating."
    ),
    FailureReason.MEMBERS_ONLY: "This video is for channel members only.",
    FailureReason.UNAVAILABLE: "This video is unavailable. It may have been removed or blocked.",
}

# yt-dlp's wording of YouTube's refusals, in lower case (section 19.8; from Dongle).
_YOUTUBE_REASONS = (
    ("private video", FailureReason.PRIVATE),
    ("confirm your age", FailureReason.SIGN_IN_REQUIRED),
    ("members-only", FailureReason.MEMBERS_ONLY),
    ("join this channel", FailureReason.MEMBERS_ONLY),
    ("not a bot", FailureReason.BLOCKED_AS_BOT),
    ("video unavailable", FailureReason.UNAVAILABLE),
)

# YouTube's text goes to logs and to administrators; it is not ours, so keep it short.
MAX_DETAIL_LENGTH = 300


class DownloadFailed(Exception):
    """The stage could not produce the audio; `reason` says why, `retryable` whether to try again."""

    def __init__(self, reason: FailureReason, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail[:MAX_DETAIL_LENGTH]
        super().__init__(f"{reason}: {self.detail}" if self.detail else str(reason))

    @property
    def retryable(self) -> bool:
        return self.reason in RETRYABLE_REASONS

    @property
    def message_for_users(self) -> str:
        return _MESSAGES_FOR_USERS.get(self.reason, GENERIC_MESSAGE)


def youtube_reason(error_text: str) -> str:
    """yt-dlp's error message without its "ERROR: [youtube] <id>: " prefix."""
    text = error_text.removeprefix("ERROR: ")
    if text.startswith("[") and ": " in text:
        text = text.split(": ", 1)[1]
    return text.strip()


def classify_youtube_error(error_text: str) -> DownloadFailed:
    """The failure that one of yt-dlp's error messages stands for.

    A message not recognised is retryable: most are network faults or YouTube
    having a bad moment, and the queue bounds the retries.
    """
    reason_text = youtube_reason(error_text)
    lowered = reason_text.lower()
    for marker, reason in _YOUTUBE_REASONS:
        if marker in lowered:
            return DownloadFailed(reason, reason_text)
    return DownloadFailed(FailureReason.DOWNLOAD_FAILED, reason_text)
