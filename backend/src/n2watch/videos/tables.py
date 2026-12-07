"""The videos and transcript_segments tables (spec section 10): shared content, stored once.

A video's transcript is its ordered segments plus, on the video's row, the
readable full text derived from them, its language, the truncated flag and the
models that made it. Only the columns transcript storage and the summary need
are here yet; discovery (M2 slice 3) adds the rest of section 10's `videos`
columns beside them.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from n2watch.core.database import Base


class TranscriptStatus(StrEnum):
    """Whether a video's transcript is stored. Only a whole transcript is ever complete (FR-08)."""

    PENDING = "pending"
    COMPLETE = "complete"


class Video(Base):
    __tablename__ = "videos"
    __table_args__ = (
        CheckConstraint(
            "transcript_status <> 'complete' OR (full_transcript IS NOT NULL "
            "AND asr_model IS NOT NULL AND aligner_model IS NOT NULL)",
            name="complete_transcript_recorded",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    youtube_video_id: Mapped[str] = mapped_column(unique=True)
    title: Mapped[str | None]  # as YouTube gives it; untrusted text
    # The language heard over the most audio, as `en` or `zh`; None if unknown or not supported.
    language: Mapped[str | None]
    # Derived from the segments when they are stored; never edited on its own (FR-10).
    full_transcript: Mapped[str | None]
    transcript_status: Mapped[TranscriptStatus] = mapped_column(
        Enum(
            TranscriptStatus,
            name="transcript_status",
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda members: [member.value for member in members],
        ),
        default=TranscriptStatus.PENDING,
    )
    transcript_truncated: Mapped[bool] = mapped_column(default=False)
    asr_model: Mapped[str | None]  # name and revision of the recogniser that made the transcript
    aligner_model: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class TranscriptSegment(Base):
    """One sentence-like stretch of a video's transcript, in integer milliseconds from the video's start.

    The times are the first and last of the segment's own timed tokens (spec §19.6).
    """

    __tablename__ = "transcript_segments"
    __table_args__ = (
        # Also the index that reads a transcript in order.
        UniqueConstraint("video_id", "segment_index"),
        CheckConstraint("segment_index >= 0", name="index_not_negative"),
        CheckConstraint("start_ms >= 0", name="start_not_negative"),
        CheckConstraint("end_ms >= start_ms", name="end_not_before_start"),
        CheckConstraint("jsonb_typeof(tokens) = 'array'", name="tokens_a_list"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    segment_index: Mapped[int]
    start_ms: Mapped[int]
    end_ms: Mapped[int]
    text: Mapped[str]
    # [{"text": ..., "start_ms": ..., "end_ms": ...}, ...], read only with the segment (OD-16).
    tokens: Mapped[list[dict[str, str | int]]] = mapped_column(JSONB)
