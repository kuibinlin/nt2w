"""The YouTube link that plays a video from a little before a moment in its transcript (FR-14).

The one place a playback link is built, for every page that shows a time.
"""

DEFAULT_LEAD_IN_SECONDS = 3
"""How much earlier than the segment playback starts, to give the moment some context (FR-14).

A user's own lead-in replaces it once the Settings page exists (M4 slice 2).
"""


def playback_url(
    youtube_video_id: str, start_ms: int, lead_in_seconds: int = DEFAULT_LEAD_IN_SECONDS
) -> str:
    """The watch address that starts `lead_in_seconds` before `start_ms`, floored to the whole second, never below zero.

    `youtube_video_id` is the checked ID stored with the video.
    """
    start_seconds = max(0, (start_ms - lead_in_seconds * 1000) // 1000)
    return f"https://www.youtube.com/watch?v={youtube_video_id}&t={start_seconds}s"
