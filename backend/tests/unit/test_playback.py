"""The playback link starts the lead-in before the segment, in whole seconds, never below zero (FR-14)."""

import pytest

from n2watch.videos.playback import DEFAULT_LEAD_IN_SECONDS, playback_url

WATCH_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_ac16_a_match_at_154_400_ms_starts_at_151_seconds() -> None:
    """AC-16 with the default lead-in; a user's own lead-in is M4 slice 2."""
    assert playback_url(WATCH_URL, 154_400, DEFAULT_LEAD_IN_SECONDS) == f"{WATCH_URL}&t=151s"


@pytest.mark.parametrize("start_ms", [0, 1, 2_000, 2_999])
def test_ac17_a_match_in_the_first_seconds_starts_at_zero(start_ms: int) -> None:
    """AC-17."""
    assert playback_url(WATCH_URL, start_ms, DEFAULT_LEAD_IN_SECONDS) == f"{WATCH_URL}&t=0s"


def test_the_start_is_floored_to_a_whole_second() -> None:
    assert playback_url(WATCH_URL, 3_999, 3) == f"{WATCH_URL}&t=0s"
    assert playback_url(WATCH_URL, 4_000, 3) == f"{WATCH_URL}&t=1s"
    assert playback_url(WATCH_URL, 10_500, 0) == f"{WATCH_URL}&t=10s"
