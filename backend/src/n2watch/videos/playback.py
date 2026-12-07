"""Links that start a video on YouTube a little before a moment in it (FR-14)."""

DEFAULT_LEAD_IN_SECONDS = 3
"""How much earlier than the segment playback starts, to give the moment some context (FR-14).

A user's own lead-in replaces it once the Settings page exists (M4 slice 2).
"""


def playback_url(youtube_url: str, start_ms: int, lead_in_seconds: int) -> str:
    """The video's watch address, starting `lead_in_seconds` before `start_ms`, in whole seconds, never below zero.

    `youtube_url` is the canonical watch address stored with the video, built
    from its checked ID (`https://www.youtube.com/watch?v=<id>`).
    """
    start_seconds = max(0, (start_ms - lead_in_seconds * 1000) // 1000)
    return f"{youtube_url}&t={start_seconds}s"
