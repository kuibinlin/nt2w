"""Each failure says whether a retry could help and what a user may be told (spec §17.3, §19.8, §19.9)."""

import pytest

from n2watch.download.failures import (
    GENERIC_MESSAGE,
    MAX_DETAIL_LENGTH,
    DownloadFailed,
    FailureReason,
    classify_youtube_error,
    youtube_reason,
)

PREFIX = "ERROR: [youtube] dQw4w9WgXcQ: "


@pytest.mark.parametrize(
    ("message", "reason"),
    [
        (
            "Private video. Sign in if you've been granted access to this video",
            FailureReason.PRIVATE,
        ),
        (
            "Sign in to confirm your age. This video may be inappropriate for some users.",
            FailureReason.SIGN_IN_REQUIRED,
        ),
        (
            "This video is available to this channel's members on level: Gold (or any higher "
            "level). Join this channel to get access to members-only content like this video.",
            FailureReason.MEMBERS_ONLY,
        ),
        ("Join this channel to get access to this video", FailureReason.MEMBERS_ONLY),
        (
            "Video unavailable. This video has been removed by the uploader",
            FailureReason.UNAVAILABLE,
        ),
    ],
    ids=["private", "age", "members-only", "join-this-channel", "unavailable"],
)
def test_c3_youtube_refusing_the_video_is_permanent_with_a_message_for_users(
    message: str, reason: FailureReason
) -> None:
    failure = classify_youtube_error(PREFIX + message)

    assert failure.reason == reason
    assert not failure.retryable
    assert failure.message_for_users != GENERIC_MESSAGE
    assert failure.detail == message


@pytest.mark.parametrize(
    ("message", "reason"),
    [
        (
            "Sign in to confirm you're not a bot. Use --cookies-from-browser or --cookies",
            FailureReason.BLOCKED_AS_BOT,
        ),
        (
            "Unable to download webpage: HTTP Error 503: Service Unavailable",
            FailureReason.DOWNLOAD_FAILED,
        ),
        ("Read timed out.", FailureReason.DOWNLOAD_FAILED),
        ("", FailureReason.DOWNLOAD_FAILED),
    ],
    ids=["bot-check", "server-error", "timeout", "no-text"],
)
def test_c3_anything_about_this_server_or_this_moment_is_retryable_with_the_generic_message(
    message: str, reason: FailureReason
) -> None:
    """The bot check is about this server, not the video (§19.8); unknown errors are retried."""
    failure = classify_youtube_error(PREFIX + message)

    assert failure.reason == reason
    assert failure.retryable
    assert failure.message_for_users == GENERIC_MESSAGE


def test_c3_the_wording_is_matched_without_regard_to_case_or_prefix() -> None:
    assert classify_youtube_error("PRIVATE VIDEO").reason == FailureReason.PRIVATE
    assert classify_youtube_error("ERROR: video unavailable").reason == FailureReason.UNAVAILABLE


@pytest.mark.parametrize(
    ("error_text", "reason_text"),
    [
        (PREFIX + "Private video", "Private video"),
        ("ERROR: Unable to connect to proxy", "Unable to connect to proxy"),
        ("[youtube] dQw4w9WgXcQ: Video unavailable", "Video unavailable"),
        ("  plain text  ", "plain text"),
    ],
)
def test_youtube_reason_drops_yt_dlps_prefix(error_text: str, reason_text: str) -> None:
    assert youtube_reason(error_text) == reason_text


def test_c3_every_reason_is_either_retryable_or_has_a_message_for_users() -> None:
    """A permanent failure a user cannot be told about would look like a silent loss."""
    for reason in FailureReason:
        failure = DownloadFailed(reason)
        assert failure.retryable != (failure.message_for_users != GENERIC_MESSAGE), reason


def test_youtubes_text_is_kept_short() -> None:
    failure = DownloadFailed(FailureReason.DOWNLOAD_FAILED, "x" * 10_000)

    assert len(failure.detail) == MAX_DETAIL_LENGTH
    assert str(failure) == f"download_failed: {'x' * MAX_DETAIL_LENGTH}"
