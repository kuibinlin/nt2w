"""WI-011 C2: the checks before download (spec §19.8, OD-09, ADR-0007)."""

from dataclasses import replace

import pytest

from nt2w.download.checks import VideoDetails, check_before_download
from nt2w.download.failures import DownloadFailed, FailureReason

LIMIT_SECONDS = 2 * 60 * 60
ORDINARY = VideoDetails(
    live_status="not_live", duration_seconds=600.0, availability="public", language="en"
)


def refusal(details: VideoDetails) -> DownloadFailed:
    with pytest.raises(DownloadFailed) as caught:
        check_before_download(details, LIMIT_SECONDS)
    assert not caught.value.retryable
    return caught.value


@pytest.mark.parametrize(
    ("live_status", "reason"),
    [
        ("is_live", FailureReason.LIVE),
        ("post_live", FailureReason.LIVE),
        ("is_upcoming", FailureReason.UPCOMING),
    ],
)
def test_c2_a_stream_that_is_not_yet_a_recording_is_refused(
    live_status: str, reason: FailureReason
) -> None:
    """post_live has ended but its recording is not yet a normal video (§19.8)."""
    assert refusal(replace(ORDINARY, live_status=live_status)).reason == reason


@pytest.mark.parametrize("live_status", ["was_live", "not_live", None])
def test_c2_a_finished_recording_or_an_ordinary_video_is_accepted(live_status: str | None) -> None:
    check_before_download(replace(ORDINARY, live_status=live_status), LIMIT_SECONDS)


def test_c2_a_video_longer_than_the_maximum_is_refused() -> None:
    failure = refusal(replace(ORDINARY, duration_seconds=LIMIT_SECONDS + 1))

    assert failure.reason == FailureReason.TOO_LONG
    assert failure.detail == "7201 s, limit 7200 s"


def test_c2_a_video_exactly_the_maximum_long_is_accepted() -> None:
    check_before_download(replace(ORDINARY, duration_seconds=LIMIT_SECONDS), LIMIT_SECONDS)


def test_c2_a_video_of_unknown_length_is_refused() -> None:
    assert (
        refusal(replace(ORDINARY, duration_seconds=None)).reason == FailureReason.UNKNOWN_DURATION
    )


@pytest.mark.parametrize(
    ("availability", "reason"),
    [
        ("private", FailureReason.PRIVATE),
        ("premium_only", FailureReason.MEMBERS_ONLY),
        ("subscriber_only", FailureReason.MEMBERS_ONLY),
        ("needs_auth", FailureReason.SIGN_IN_REQUIRED),
    ],
)
def test_c2_a_video_only_some_accounts_may_watch_is_refused(
    availability: str, reason: FailureReason
) -> None:
    assert refusal(replace(ORDINARY, availability=availability)).reason == reason


@pytest.mark.parametrize("availability", ["public", "unlisted", None])
def test_c2_a_public_or_unlisted_video_is_accepted(availability: str | None) -> None:
    check_before_download(replace(ORDINARY, availability=availability), LIMIT_SECONDS)


@pytest.mark.parametrize(
    "language",
    ["en", "en-US", "EN-gb", "zh", "zh-Hans", "zh-TW", "zh_CN", "zh-HK", "cmn", None, ""],
)
def test_c2_english_chinese_and_unlabelled_videos_are_accepted(language: str | None) -> None:
    """ADR-0007: a missing label never counts against a video (§19.8)."""
    check_before_download(replace(ORDINARY, language=language), LIMIT_SECONDS)


@pytest.mark.parametrize("language", ["fr", "ja", "ms", "yue", "es-419", "eng"])
def test_c2_a_video_labelled_neither_english_nor_chinese_is_refused(language: str) -> None:
    """ADR-0007. `eng` is not a code YouTube uses; only the subtags en, zh and cmn count."""
    failure = refusal(replace(ORDINARY, language=language))

    assert failure.reason == FailureReason.UNSUPPORTED_LANGUAGE
    assert failure.detail == f"labelled {language}"
