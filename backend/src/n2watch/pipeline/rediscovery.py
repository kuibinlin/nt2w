"""A video discovery finds again: queue what it still lacks, in discovery's transaction (FR-08).

Discovery itself queues `process_video` for a video without a transcript. A
transcribed video without a summary gets its summary job again, for example
after the model server was down long enough for the last one to fail; that is
bounded, as `process_video` is, because scheduled checks find the same videos
again and again. Every video gets the deliveries it lacks, such as those of a
user who followed its channel since it was summarised.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.jobs.tables import JobStage, JobStatus, ProcessingJob
from n2watch.notifications.deliveries import enqueue_deliveries
from n2watch.pipeline.transcription_stage import queue_summary
from n2watch.summaries.service import has_any_summary
from n2watch.videos.transcripts import read_video

# After this many summary jobs failed for good, only an explicit reprocessing
# tries again (FR-08: bounded retries).
MAX_FAILED_SUMMARY_JOBS = 3


async def queue_what_is_missing(session: AsyncSession, video_id: uuid.UUID) -> None:
    """Queue the video's summary job if it is transcribed and has none, and its missing deliveries."""
    video = await read_video(session, video_id)
    if video is None or not video.transcript_complete:
        return
    if not await has_any_summary(session, video_id):
        if await _failed_summary_jobs(session, video_id) < MAX_FAILED_SUMMARY_JOBS:
            # Nothing is queued while one is waiting or running (the job key's index).
            await queue_summary(session, video_id)
        return
    await enqueue_deliveries(session, video_id)


async def _failed_summary_jobs(session: AsyncSession, video_id: uuid.UUID) -> int:
    count = await session.scalar(
        select(func.count()).where(
            ProcessingJob.video_id == video_id,
            ProcessingJob.stage == JobStage.SUMMARISE_VIDEO,
            ProcessingJob.status == JobStatus.FAILED,
        )
    )
    return count or 0
