"""Check the yt-dlp walk against YouTube itself: one small channel, three requests.

Not a test: run by hand after yt-dlp changes, or when walks start to fail,

    cd backend && uv run python tests/live/youtube_history_walk.py

The unit tests give the walk a fake yt-dlp, shaped as yt-dlp's source says
(`tests/unit/discovery/test_history.py`); they cannot notice YouTube or
yt-dlp changing what a lookup returns. This walks the channel of the first
video on YouTube, which has that one video and no Live tab, and stops with a
message if the walk fails (a missing tab no longer recognised, for one), if
the video comes back without its exact time, date or length, or if yt-dlp ran
YouTube's player code after all: that is what once took a walk past its
worker's memory (ADR-0005's amendment), and nothing else here would show it.
"""

import asyncio
import resource
import sys
from datetime import UTC, date, datetime

from n2watch.discovery.history import YtDlpHistory
from n2watch.discovery.sources import SourceUnavailable

CHANNEL_ID = "UC4QobU6STFB0P71PMvOGN5A"
VIDEO_ID = "jNQXAC9IVRw"
BEFORE_YOUTUBE = datetime(2005, 1, 1, tzinfo=UTC)

# The player's code runs in Deno, a child process of about 300 MiB; without it
# yt-dlp's largest child took 4 MiB (both measured 2026-12-09).
PLAYER_RAN_ABOVE_MIB = 64
# `ru_maxrss` is in bytes on macOS and in kibibytes on Linux.
MAXRSS_UNITS_PER_MIB = 1024 * 1024 if sys.platform == "darwin" else 1024


async def main() -> None:
    history = YtDlpHistory(
        timeout_seconds=30, max_videos_per_tab=50, concurrent_walks=1, include_shorts=False
    )

    try:
        listing = await history.uploads_since(CHANNEL_ID, BEFORE_YOUTUBE)
    except SourceUnavailable as failure:
        sys.exit(f"the walk failed: {failure}")

    found = {upload.youtube_video_id: upload for upload in listing.uploads}
    if VIDEO_ID not in found:
        sys.exit(f"the walk did not list {VIDEO_ID}; it listed {sorted(found)}")
    video = found[VIDEO_ID]
    print(
        f"{VIDEO_ID}: published {video.publication.published_at}, "
        f"{video.duration_seconds} s, live status {video.live_status}"
    )
    problems = []
    if video.publication.published_at is None:
        problems.append("no exact publication time")
    if video.publication.publication_date != date(2005, 4, 24):
        problems.append(f"publication date {video.publication.publication_date}, not 2005-04-24")
    if video.duration_seconds != 19:
        problems.append(f"length {video.duration_seconds} s, not 19 s")
    largest_child = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    largest_child_mib = largest_child / MAXRSS_UNITS_PER_MIB
    print(f"largest process yt-dlp started: {largest_child_mib:.0f} MiB")
    if largest_child_mib > PLAYER_RAN_ABOVE_MIB:
        problems.append("yt-dlp ran YouTube's player code: `player_skip` no longer skips it")
    if problems:
        sys.exit("the walk no longer reads a video as it did: " + "; ".join(problems))
    print("the walk reads YouTube as the unit tests assume")


if __name__ == "__main__":
    asyncio.run(main())
