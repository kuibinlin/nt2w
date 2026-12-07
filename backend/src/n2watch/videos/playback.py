"""The YouTube link that plays a video from a moment in its transcript (FR-14)."""


def playback_url(youtube_video_id: str, start_ms: int) -> str:
    """The watch address that starts at `start_ms`, floored to the whole second.

    The one place a playback link is built, so that the user's lead-in
    (M4 slice 2: start a few seconds early, clamped to zero) is added here.
    """
    start_seconds = start_ms // 1000
    return f"https://www.youtube.com/watch?v={youtube_video_id}&t={start_seconds}s"
