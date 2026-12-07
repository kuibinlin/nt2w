"""WI-018: the link that plays a video from a segment's start (FR-14, without the lead-in of M4 slice 2)."""

import pytest

from n2watch.videos.playback import playback_url


@pytest.mark.parametrize(
    ("start_ms", "seconds"),
    [(154_400, 154), (2_000, 2), (1_999, 1), (999, 0), (0, 0), (3_600_000, 3600)],
)
def test_the_link_starts_at_the_segments_whole_second(start_ms: int, seconds: int) -> None:
    assert playback_url("dQw4w9WgXcQ", start_ms) == (
        f"https://www.youtube.com/watch?v=dQw4w9WgXcQ&t={seconds}s"
    )
