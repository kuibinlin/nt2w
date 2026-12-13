"""Reading shared content as one user: the feed, the videos list, a video and its transcript (spec §11).

Every query here has the access rule, `video_is_visible_to`, in its WHERE
clause, so a video the user may not see is never read, counted or paged
over: asking for it is the same as asking for one that does not exist.
Each function owns its short, read-only transaction.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import (
    DateTime,
    ScalarSelect,
    Select,
    and_,
    cast,
    exists,
    func,
    select,
    true,
    tuple_,
)
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.channels.service import video_is_visible_to
from nt2w.channels.tables import Channel
from nt2w.core.pagination import ListPosition
from nt2w.jobs.tables import JobStage, JobStatus, ProcessingJob
from nt2w.summaries.tables import Summary
from nt2w.transcription.joining import join_texts
from nt2w.videos.publication import published_on_dates
from nt2w.videos.tables import PublicationPrecision, TranscriptSegment, TranscriptStatus, Video

SEGMENTS_PER_PARAGRAPH = 5
"""The readable transcript is shown in paragraphs of this many segments (FR-10)."""

FEED_PERIOD = timedelta(days=7)
"""How far back the feed reaches: it ends ("You are caught up"), and Videos holds the rest."""


class VideoNotFound(Exception):
    """No video the user may see has this ID: it does not exist, or its channel is not theirs."""


class ProcessingState(StrEnum):
    """How far the pipeline has come with a video, as its reader is told (design brief, T4)."""

    QUEUED = "queued"
    """Waiting for a worker, or for its next attempt."""
    TRANSCRIBING = "transcribing"
    """Being downloaded and transcribed (one job, OD-35)."""
    SUMMARISING = "summarising"
    """Transcribed; the summary is not written yet."""
    SUMMARY_FAILED = "summary_failed"
    """Transcribed, so the transcript can be read, but the summary failed for good."""
    READY = "ready"
    """Transcript and summary are both there."""
    NO_SPEECH = "no_speech"
    """Transcribed, but no speech was heard (music, silence), so there is no text and no summary."""
    FAILED = "failed"
    """Processing failed for good."""


@dataclass(frozen=True)
class VideoSummary:
    text: str
    language: str  # `en` or `zh`


@dataclass(frozen=True)
class LibraryVideo:
    """A video as its reader sees it: what YouTube said of it, how far it is, and its summary."""

    id: uuid.UUID
    youtube_video_id: str
    title: str | None  # untrusted text from YouTube
    youtube_url: str
    youtube_channel_id: str
    channel_name: str | None
    published_at: datetime | None  # None when YouTube gave the date only (ADR-0011)
    publication_date: date
    publication_precision: PublicationPrecision
    duration_seconds: int | None
    language: str | None
    transcript_truncated: bool
    processing_state: ProcessingState
    summary: VideoSummary | None  # the newest one, if any
    position: ListPosition
    """Its place in the lists, for the cursor of the page it ends."""


@dataclass(frozen=True)
class TimedSegment:
    index: int
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class VideoTranscript:
    youtube_video_id: str
    language: str | None
    truncated: bool
    paragraphs: tuple[str, ...]
    """The readable full text in paragraphs; empty until the transcript is complete."""
    segments: tuple[TimedSegment, ...]  # in order; empty until the transcript is complete


# Lists are newest publication first. A video known only by its date has no
# time, so it is placed at the start of that date in UTC; this is an order,
# never shown as a time.
_sort_time = func.coalesce(
    Video.published_at, func.timezone("UTC", cast(Video.publication_date, DateTime))
)


async def list_feed(
    session: AsyncSession, user_id: uuid.UUID, now: datetime, limit: int, after: ListPosition | None
) -> list[LibraryVideo]:
    """The user's videos published in the last `FEED_PERIOD` before `now`, newest first."""
    statement = _visible_videos(user_id, limit, after).where(_sort_time >= now - FEED_PERIOD)
    return await _read_list(session, statement)


@dataclass(frozen=True)
class ChosenDates:
    """Publication dates a person chose, both included and either may be missing, in their time zone."""

    published_from: date | None
    published_to: date | None
    user_timezone: ZoneInfo


async def list_videos(
    session: AsyncSession,
    user_id: uuid.UUID,
    limit: int,
    after: ListPosition | None,
    youtube_channel_id: str | None = None,
    dates: ChosenDates | None = None,
) -> list[LibraryVideo]:
    """All the user's videos, newest first, or only one channel's, or only those of some dates."""
    statement = _visible_videos(user_id, limit, after)
    if youtube_channel_id is not None:
        statement = statement.where(Channel.youtube_channel_id == youtube_channel_id)
    if dates is not None:
        statement = statement.where(
            *published_on_dates(dates.published_from, dates.published_to, dates.user_timezone)
        )
    return await _read_list(session, statement)


async def read_video(
    session: AsyncSession, user_id: uuid.UUID, youtube_video_id: str
) -> LibraryVideo:
    """One of the user's videos.

    Raises:
        VideoNotFound: the user may see no video with this ID.
    """
    statement = _visible_videos(user_id, limit=1, after=None).where(
        Video.youtube_video_id == youtube_video_id
    )
    videos = await _read_list(session, statement)
    if not videos:
        raise VideoNotFound
    return videos[0]


async def read_video_transcript(
    session: AsyncSession, user_id: uuid.UUID, youtube_video_id: str
) -> VideoTranscript:
    """One of the user's videos' transcript: its readable text in paragraphs, and its segments in order.

    The paragraphs are the segments joined as the stored full text is joined
    (`join_texts`), a few segments at a time: the words are the same, only
    broken into paragraphs for reading (FR-10). One statement, as in
    `videos.transcripts.read_transcript`, so that a replacement committed
    meanwhile cannot mix two transcripts.

    Raises:
        VideoNotFound: the user may see no video with this ID.
    """
    is_complete = Video.transcript_status == TranscriptStatus.COMPLETE
    statement = (
        select(
            Video.language,
            Video.transcript_truncated,
            TranscriptSegment.segment_index,
            TranscriptSegment.start_ms,
            TranscriptSegment.end_ms,
            TranscriptSegment.text,
        )
        .outerjoin(TranscriptSegment, and_(TranscriptSegment.video_id == Video.id, is_complete))
        .where(
            Video.youtube_video_id == youtube_video_id,
            video_is_visible_to(user_id, Video.channel_id),
        )
        .order_by(TranscriptSegment.segment_index)
    )
    async with session.begin():
        rows = (await session.execute(statement)).all()
    if not rows:
        raise VideoNotFound

    video = rows[0]
    segments = tuple(
        TimedSegment(row.segment_index, row.start_ms, row.end_ms, row.text)
        for row in rows
        if row.segment_index is not None
    )
    return VideoTranscript(
        youtube_video_id=youtube_video_id,
        language=video.language,
        truncated=video.transcript_truncated,
        paragraphs=tuple(
            join_texts(segment.text for segment in segments[start : start + SEGMENTS_PER_PARAGRAPH])
            for start in range(0, len(segments), SEGMENTS_PER_PARAGRAPH)
        ),
        segments=segments,
    )


def processing_state(
    transcript_complete: bool,
    has_speech: bool,
    has_summary: bool,
    transcription_job_status: str | None,
    summary_job_status: str | None,
) -> ProcessingState:
    """What the stored transcript and summary, and the newest job of each stage, say of a video."""
    if transcript_complete:
        if not has_speech:
            return ProcessingState.NO_SPEECH
        if has_summary:
            return ProcessingState.READY
        if summary_job_status == JobStatus.FAILED:
            return ProcessingState.SUMMARY_FAILED
        return ProcessingState.SUMMARISING
    if transcription_job_status == JobStatus.RUNNING:
        return ProcessingState.TRANSCRIBING
    if transcription_job_status == JobStatus.FAILED:
        return ProcessingState.FAILED
    # Queued, waiting to retry, or not queued yet: discovery queues it.
    return ProcessingState.QUEUED


def _newest_job_status(stage: JobStage) -> ScalarSelect[str]:
    """The status of the video's newest job of this stage: a newer one, queued after a failure, is what counts."""
    return (
        select(ProcessingJob.status)
        .where(ProcessingJob.video_id == Video.id, ProcessingJob.stage == stage)
        .order_by(ProcessingJob.created_at.desc(), ProcessingJob.id.desc())
        .limit(1)
        .scalar_subquery()
    )


def _visible_videos(user_id: uuid.UUID, limit: int, after: ListPosition | None) -> Select[Any]:
    newest_summary = (
        select(Summary.summary_text, Summary.language)
        .where(Summary.video_id == Video.id)
        .order_by(Summary.created_at.desc(), Summary.id.desc())
        .limit(1)
        .lateral("newest_summary")
    )
    has_speech = exists().where(TranscriptSegment.video_id == Video.id)
    statement = (
        select(
            Video,
            Channel.youtube_channel_id,
            Channel.name.label("channel_name"),
            _newest_job_status(JobStage.PROCESS_VIDEO).label("transcription_job_status"),
            _newest_job_status(JobStage.SUMMARISE_VIDEO).label("summary_job_status"),
            has_speech.label("has_speech"),
            newest_summary.c.summary_text,
            newest_summary.c.language.label("summary_language"),
            _sort_time.label("sort_time"),
        )
        .join(Channel, Channel.id == Video.channel_id)
        .outerjoin(newest_summary, true())
        .where(video_is_visible_to(user_id, Video.channel_id))
        .order_by(_sort_time.desc(), Video.id.desc())
        .limit(limit)
    )
    if after is not None:
        statement = statement.where(tuple_(_sort_time, Video.id) < (after.time, after.id))
    return statement


async def _read_list(session: AsyncSession, statement: Select[Any]) -> list[LibraryVideo]:
    async with session.begin():
        rows = (await session.execute(statement)).all()
    return [
        LibraryVideo(
            id=row.Video.id,
            youtube_video_id=row.Video.youtube_video_id,
            title=row.Video.title,
            youtube_url=row.Video.youtube_url,
            youtube_channel_id=row.youtube_channel_id,
            channel_name=row.channel_name,
            published_at=row.Video.published_at,
            publication_date=row.Video.publication_date,
            publication_precision=row.Video.publication_precision,
            duration_seconds=row.Video.duration_seconds,
            language=row.Video.language,
            transcript_truncated=row.Video.transcript_truncated,
            processing_state=processing_state(
                row.Video.transcript_status == TranscriptStatus.COMPLETE,
                row.has_speech,
                row.summary_text is not None,
                row.transcription_job_status,
                row.summary_job_status,
            ),
            summary=None
            if row.summary_text is None
            else VideoSummary(row.summary_text, row.summary_language),
            position=ListPosition(row.sort_time, row.Video.id),
        )
        for row in rows
    ]
