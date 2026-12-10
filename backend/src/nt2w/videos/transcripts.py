"""Store a video's transcript whole or not at all, and read it back (FR-10, spec §17.5); note its length.

The canonical transcript is the ordered segment sequence; the readable full text
is derived from it in the same step. The functions work in the caller's
transaction and never commit, so that the transcription worker commits the
transcript together with its job's completion and the next stage's outbox event
(spec §17.3). They apply no access rule: they are for the pipeline, which acts
for no user.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import delete, exists, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.transcription.joining import join_texts
from nt2w.transcription.reconciliation import TimedToken
from nt2w.transcription.segments import Segment, check_order
from nt2w.videos.tables import TranscriptSegment, TranscriptStatus, Video


@dataclass(frozen=True)
class Transcript:
    """What one recognition run made of a video: its segments in order, and how they were made."""

    language: str | None  # `en` or `zh`; None if unknown or not supported
    segments: tuple[Segment, ...]
    truncated: bool  # the recogniser stopped at its token limit in some chunk (FR-09)
    asr_model: str
    aligner_model: str


@dataclass(frozen=True)
class StoredVideo:
    """What the pipeline needs to know of a video before it works on it."""

    youtube_video_id: str
    title: str | None  # as YouTube gives it; untrusted text
    transcript_complete: bool


class VideoNotFound(Exception):
    """No video has this ID."""


async def read_video(session: AsyncSession, video_id: uuid.UUID) -> StoredVideo | None:
    """The video's YouTube ID, title and whether its transcript is complete, or None if there is no such video."""
    row = (
        await session.execute(
            select(Video.youtube_video_id, Video.title, Video.transcript_status).where(
                Video.id == video_id
            )
        )
    ).one_or_none()
    if row is None:
        return None
    return StoredVideo(
        youtube_video_id=row.youtube_video_id,
        title=row.title,
        transcript_complete=row.transcript_status == TranscriptStatus.COMPLETE,
    )


async def store_first_transcript(
    session: AsyncSession, video_id: uuid.UUID, transcript: Transcript
) -> bool:
    """Store the video's transcript unless it has a complete one already, which it keeps; True if stored.

    The normal path of the pipeline (FR-08): a video is transcribed once.
    Replacing a complete transcript is an explicit reprocess, an administrative
    action that calls `store_transcript` itself. The check is made under the
    video's row lock, so two writers cannot both find it incomplete.

    Raises:
        AlignmentError, VideoNotFound: as `store_transcript`.
    """
    status = await session.scalar(
        select(Video.transcript_status).where(Video.id == video_id).with_for_update()
    )
    if status is None:
        raise VideoNotFound(video_id)
    if status == TranscriptStatus.COMPLETE:
        return False
    await store_transcript(session, video_id, transcript)
    return True


async def store_transcript(
    session: AsyncSession, video_id: uuid.UUID, transcript: Transcript
) -> None:
    """Make this the video's complete transcript, replacing any other wholly; the same one again is a no-op.

    The readable full text is derived from the segments here. Nothing is
    committed: if the caller's transaction fails, the old transcript stays as it
    was, and no other transaction ever sees part of the new one.

    Raises:
        AlignmentError: a segment starts below zero, ends before it starts, or
            starts before the one ahead of it (spec §19.6); nothing is written.
        VideoNotFound: there is no such video.
    """
    check_order(transcript.segments)

    # Two writers of one video take turns; the second then sees the first's transcript.
    locked = await session.scalar(select(Video.id).where(Video.id == video_id).with_for_update())
    if locked is None:
        raise VideoNotFound(video_id)
    # An identical repeat writes nothing, so it never counts as a new transcript,
    # and will not remove the summaries made from this one (spec §19.6).
    if await read_transcript(session, video_id) == transcript:
        return

    await session.execute(delete(TranscriptSegment).where(TranscriptSegment.video_id == video_id))
    if transcript.segments:
        await session.execute(
            insert(TranscriptSegment),
            [
                {
                    "video_id": video_id,
                    "segment_index": index,
                    "start_ms": segment.start_ms,
                    "end_ms": segment.end_ms,
                    "text": segment.text,
                    "tokens": [
                        {"text": token.text, "start_ms": token.start_ms, "end_ms": token.end_ms}
                        for token in segment.tokens
                    ],
                }
                for index, segment in enumerate(transcript.segments)
            ],
        )
    await session.execute(
        update(Video)
        .where(Video.id == video_id)
        .values(
            language=transcript.language,
            full_transcript=join_texts(segment.text for segment in transcript.segments),
            transcript_status=TranscriptStatus.COMPLETE,
            transcript_truncated=transcript.truncated,
            asr_model=transcript.asr_model,
            aligner_model=transcript.aligner_model,
        )
    )


async def record_duration(
    session: AsyncSession, video_id: uuid.UUID, duration_seconds: int
) -> None:
    """Note the video's length, measured on its audio, unless a source gave it already.

    YouTube's RSS feed, which finds most new videos, does not give a length; the
    audio downloaded for the transcript does.
    """
    await session.execute(
        update(Video)
        .where(Video.id == video_id, Video.duration_seconds.is_(None))
        .values(duration_seconds=duration_seconds)
    )


async def read_transcript(session: AsyncSession, video_id: uuid.UUID) -> Transcript | None:
    """The video's complete transcript with its segments in order, or None if it has none yet.

    Applies no access rule: it is for the pipeline, which acts for no user.
    What a user reads goes through `library.service.read_video_transcript`,
    which has the access rule in its query.
    """
    # One statement, so that the video's columns and its segments come from one
    # snapshot even when a replacement commits while the transcript is read. A
    # transcript with no speech gives one row with no segment in it.
    rows = (
        await session.execute(
            select(
                Video.language,
                Video.transcript_truncated,
                Video.asr_model,
                Video.aligner_model,
                TranscriptSegment.text,
                TranscriptSegment.start_ms,
                TranscriptSegment.end_ms,
                TranscriptSegment.tokens,
            )
            .outerjoin(TranscriptSegment, TranscriptSegment.video_id == Video.id)
            .where(Video.id == video_id, Video.transcript_status == TranscriptStatus.COMPLETE)
            .order_by(TranscriptSegment.segment_index)
        )
    ).all()
    if not rows:
        return None

    video = rows[0]
    # The complete_transcript_recorded constraint guarantees these on a complete transcript.
    assert video.asr_model is not None and video.aligner_model is not None
    segments = tuple(
        Segment(
            text=row.text,
            start_ms=row.start_ms,
            end_ms=row.end_ms,
            tokens=tuple(
                TimedToken(str(token["text"]), int(token["start_ms"]), int(token["end_ms"]))
                for token in row.tokens
            ),
        )
        for row in rows
        if row.text is not None
    )
    return Transcript(
        language=video.language,
        segments=segments,
        truncated=video.transcript_truncated,
        asr_model=video.asr_model,
        aligner_model=video.aligner_model,
    )


async def has_speech(session: AsyncSession, video_id: uuid.UUID) -> bool:
    """Whether the video's transcript has a segment.

    A complete transcript without one is of audio in which the recogniser heard
    no words, such as music or silence (spec §19.6): the video is done, and has
    nothing to summarise or search.
    """
    found = await session.scalar(select(exists().where(TranscriptSegment.video_id == video_id)))
    return bool(found)


async def read_full_transcript(session: AsyncSession, video_id: uuid.UUID) -> str | None:
    """The readable full text of the video's complete transcript, or None if it has none yet.

    Applies no access rule, as `read_transcript`.
    """
    full_transcript: str | None = await session.scalar(
        select(Video.full_transcript).where(
            Video.id == video_id, Video.transcript_status == TranscriptStatus.COMPLETE
        )
    )
    return full_transcript
