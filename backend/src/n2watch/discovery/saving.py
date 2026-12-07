"""Saving discovered uploads: one canonical video row each, and one processing job each (FR-07, FR-08).

Works in the caller's transaction and never commits, so that a sync run's
videos, their jobs and the run's outcome are written together.
"""

import uuid
from collections.abc import Awaitable, Callable, Sequence

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.discovery.sources import Upload
from n2watch.download.video_ids import watch_url
from n2watch.jobs.service import enqueue_job
from n2watch.jobs.tables import JobStage, JobStatus, ProcessingJob
from n2watch.videos.tables import PublicationPrecision, Video

# A video's processing is queued again after it failed (a stream that was not
# yet available, say), but not after this many failed jobs, each with its own
# retries: scheduled checks keep finding the same videos.
MAX_FAILED_PROCESSING_JOBS = 3


VideoSaved = Callable[[AsyncSession, uuid.UUID], Awaitable[object]]
"""Called with each saved video, in the caller's transaction: the pipeline's `queue_what_is_missing` (WI-017)."""


async def save_uploads(
    session: AsyncSession,
    channel_id: uuid.UUID,
    uploads: Sequence[Upload],
    on_video_saved: VideoSaved | None = None,
) -> int:
    """Save each upload as a video of the channel and queue its processing unless it is queued or done.

    Returns how many processing jobs were queued. Two runs saving the same
    video at once make one row and one job: the upsert locks the row and the
    job's unique index refuses a second while the first is active or after it
    succeeded. A video whose job failed is queued again when a run finds it,
    up to `MAX_FAILED_PROCESSING_JOBS` times: scheduled checks find the same
    videos again and again, and a video that keeps failing is left for an
    explicit reprocessing (FR-08: bounded retries).

    `on_video_saved` is called for every video, new or found again, so that a
    video processed already gets what it lacks, such as the deliveries of a
    new follower (FR-08).
    """
    queued = 0
    # The same order in every run, so that two runs locking the same rows cannot deadlock.
    for upload in sorted(uploads, key=lambda upload: upload.youtube_video_id):
        video_id = await _upsert_video(session, channel_id, upload)
        if on_video_saved is not None:
            await on_video_saved(session, video_id)
        if await _failed_processing_jobs(session, video_id) >= MAX_FAILED_PROCESSING_JOBS:
            continue
        job_id = await enqueue_job(
            session, JobStage.PROCESS_VIDEO, f"process_video:{video_id}", video_id=video_id
        )
        if job_id is not None:
            queued += 1
    return queued


async def _failed_processing_jobs(session: AsyncSession, video_id: uuid.UUID) -> int:
    count = await session.scalar(
        select(func.count()).where(
            ProcessingJob.video_id == video_id,
            ProcessingJob.stage == JobStage.PROCESS_VIDEO,
            ProcessingJob.status == JobStatus.FAILED,
        )
    )
    return count or 0


async def _upsert_video(session: AsyncSession, channel_id: uuid.UUID, upload: Upload) -> uuid.UUID:
    """The video's row, created or refreshed with what the source says, in one statement.

    A title or duration the source does not give keeps the stored one. An
    exact publication time, once stored, is never replaced by a date alone.
    """
    publication = upload.publication
    statement = insert(Video).values(
        youtube_video_id=upload.youtube_video_id,
        channel_id=channel_id,
        title=upload.title,
        youtube_url=watch_url(upload.youtube_video_id),
        published_at=publication.published_at,
        publication_date=publication.publication_date,
        publication_precision=(
            PublicationPrecision.EXACT
            if publication.published_at is not None
            else PublicationPrecision.DATE
        ),
        duration_seconds=upload.duration_seconds,
    )
    new = statement.excluded
    stored_is_exact = Video.publication_precision == PublicationPrecision.EXACT
    video_id: uuid.UUID | None = await session.scalar(
        statement.on_conflict_do_update(
            index_elements=[Video.youtube_video_id],
            set_={
                "title": func.coalesce(new.title, Video.title),
                "duration_seconds": func.coalesce(new.duration_seconds, Video.duration_seconds),
                "published_at": case((stored_is_exact, Video.published_at), else_=new.published_at),
                "publication_date": case(
                    (stored_is_exact, Video.publication_date), else_=new.publication_date
                ),
                "publication_precision": case(
                    (stored_is_exact, Video.publication_precision),
                    else_=new.publication_precision,
                ),
                # ON CONFLICT DO UPDATE does not apply the column's onupdate.
                "updated_at": func.now(),
            },
        ).returning(Video.id)
    )
    assert video_id is not None  # an upsert always returns its row
    return video_id
