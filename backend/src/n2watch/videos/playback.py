"""The YouTube link that plays a video from a little before a moment in its transcript (FR-14).

The one place a playback link is built, for every page that shows a time.
"""


def playback_url(youtube_video_id: str, start_ms: int, lead_in_seconds: int) -> str:
    """The watch address that starts `lead_in_seconds` before `start_ms`, floored to the whole second, never below zero.

    `youtube_video_id` is the checked ID stored with the video; `lead_in_seconds`
    is the user's (3 unless they chose another, `accounts.tables`), which gives
    the moment some context. It has no default, so that a caller cannot
    forget the user's and silently use 3.
    """
    start_seconds = max(0, (start_ms - lead_in_seconds * 1000) // 1000)
    return f"https://www.youtube.com/watch?v={youtube_video_id}&t={start_seconds}s"
