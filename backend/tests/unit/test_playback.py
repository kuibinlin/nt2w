"""The playback link starts the lead-in before the segment, in whole seconds, never below zero (FR-14)."""

import pytest

from n2watch.accounts.tables import DEFAULT_LEAD_IN_SECONDS, MAX_LEAD_IN_SECONDS
from n2watch.videos.playback import playback_url

WATCH_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_ac16_a_match_at_154_400_ms_starts_at_151_seconds() -> None:
    """AC-16 with the default lead-in, which is 3 seconds (FR-13)."""
    assert DEFAULT_LEAD_IN_SECONDS == 3
    assert playback_url("dQw4w9WgXcQ", 154_400, DEFAULT_LEAD_IN_SECONDS) == f"{WATCH_URL}&t=151s"


def test_ac16_a_users_own_lead_in_moves_the_start() -> None:
    assert playback_url("dQw4w9WgXcQ", 154_400, 10) == f"{WATCH_URL}&t=144s"
    assert playback_url("dQw4w9WgXcQ", 154_400, 0) == f"{WATCH_URL}&t=154s"


@pytest.mark.parametrize("start_ms", [0, 1, 2_000, 2_999, 3_999])
def test_ac17_a_match_in_the_first_seconds_starts_at_zero(start_ms: int) -> None:
    """AC-17."""
    assert playback_url("dQw4w9WgXcQ", start_ms, DEFAULT_LEAD_IN_SECONDS) == f"{WATCH_URL}&t=0s"


@pytest.mark.parametrize("start_ms", [2_000, 29_999])
def test_ac17_the_longest_lead_in_is_clamped_at_zero_too(start_ms: int) -> None:
    assert playback_url("dQw4w9WgXcQ", start_ms, MAX_LEAD_IN_SECONDS) == f"{WATCH_URL}&t=0s"


@pytest.mark.parametrize(
    ("start_ms", "lead_in_seconds", "seconds"),
    [(4_000, 3, 1), (10_500, 0, 10), (999, 0, 0), (3_600_000, 0, 3600), (3_600_000, 10, 3590)],
)
def test_the_start_is_the_lead_in_earlier_floored_to_a_whole_second(
    start_ms: int, lead_in_seconds: int, seconds: int
) -> None:
    assert playback_url("dQw4w9WgXcQ", start_ms, lead_in_seconds) == f"{WATCH_URL}&t={seconds}s"
