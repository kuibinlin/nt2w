"""WI-011 C1: only a checked 11-character video ID becomes an address for yt-dlp (spec §19.2, §19.8)."""

import pytest

from nt2w.download.video_ids import is_video_id, watch_url


@pytest.mark.parametrize("video_id", ["dQw4w9WgXcQ", "av--C29qSFY", "___________", "-abcdefghij"])
def test_c1_an_eleven_character_id_is_accepted(video_id: str) -> None:
    assert is_video_id(video_id)
    assert watch_url(video_id) == f"https://www.youtube.com/watch?v={video_id}"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "dQw4w9WgXc",
        "dQw4w9WgXcQQ",
        "dQw4w9WgXcQ\n",
        " dQw4w9WgXcQ",
        "../../etc/pa",
        "dQw4w9WgX/Q",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "dQw4w9WgXc&",
        "dQw4w9WgX Q",
        "١٢٣٤٥٦٧٨٩٠١",
        "dQw4w9WgXcé",
    ],
    ids=[
        "empty",
        "too-short",
        "too-long",
        "trailing-newline",
        "leading-space",
        "path-traversal",
        "slash",
        "a-whole-url",
        "query-character",
        "space",
        "non-ascii-digits",
        "accented-letter",
    ],
)
def test_c1_anything_else_is_refused(text: str) -> None:
    assert not is_video_id(text)
    with pytest.raises(ValueError, match="not a YouTube video ID"):
        watch_url(text)
