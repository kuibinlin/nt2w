"""YouTube video IDs, and the only address built from them that reaches yt-dlp.

yt-dlp reads thousands of sites and local files, so it is never given text
from outside: only a checked 11-character ID, inside a URL built here
(spec sections 19.2 and 19.8).
"""

import re

_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}", re.ASCII)


def is_video_id(text: str) -> bool:
    return _VIDEO_ID.fullmatch(text) is not None


def watch_url(video_id: str) -> str:
    """The canonical watch address of a video.

    Raises:
        ValueError: the text is not a video ID.
    """
    if not is_video_id(video_id):
        raise ValueError("not a YouTube video ID")
    return f"https://www.youtube.com/watch?v={video_id}"
