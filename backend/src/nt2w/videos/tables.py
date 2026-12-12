"""The videos and transcript_segments tables (spec section 10): shared content, stored once.

A video's row holds what discovery learnt about it (its channel, title and
publication) and its transcript's state. The transcript itself is its ordered
segments plus, on the video's row, the readable full text derived from them,
its language, the truncated flag and the models that made it.
"""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nt2w.core.database import Base


class TranscriptStatus(StrEnum):
    """Whether a video's transcript is stored. Only a whole transcript is ever complete (FR-08)."""

    PENDING = "pending"
    COMPLETE = "complete"


class PublicationPrecision(StrEnum):
    """How much of a video's publication YouTube told us (ADR-0011)."""

    EXACT = "exact"
    """The moment: `published_at` is set, and `publication_date` is its date in UTC."""
    DATE = "date"
    """The calendar date only: `published_at` is empty; no time is made up."""


class Video(Base):
    __tablename__ = "videos"
    __table_args__ = (
        CheckConstraint(
            "(publication_precision = 'exact') = (published_at IS NOT NULL)",
            name="published_at_only_when_exact",
        ),
        CheckConstraint("duration_seconds >= 0", name="duration_not_negative"),
        CheckConstraint(
            "transcript_status <> 'complete' OR (full_transcript IS NOT NULL "
            "AND asr_model IS NOT NULL AND aligner_model IS NOT NULL)",
            name="complete_transcript_recorded",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    youtube_video_id: Mapped[str] = mapped_column(unique=True)
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"), index=True)
    title: Mapped[str | None]  # as YouTube gives it; untrusted text
    youtube_url: Mapped[str]  # the canonical watch address, built from the checked ID
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    publication_date: Mapped[date]
    publication_precision: Mapped[PublicationPrecision] = mapped_column(
        Enum(
            PublicationPrecision,
            name="publication_precision",
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda members: [member.value for member in members],
        )
    )
    duration_seconds: Mapped[int | None]  # unknown until a source gives it
    # The language heard over the most audio, as `en` or `zh`; None if unknown or not supported.
    language: Mapped[str | None]
    # Derived from the segments when they are stored; never edited on its own (FR-10).
    full_transcript: Mapped[str | None]
    # The full text as search compares it (search/expressions.py), kept by the
    # database so that a search does not normalise every candidate's text again.
    # Not loaded unless asked for.
    searchable_transcript: Mapped[str | None] = mapped_column(
        Computed("lower(normalize(full_transcript, NFC))", persisted=True), deferred=True
    )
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

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    segment_index: Mapped[int]
    start_ms: Mapped[int]
    end_ms: Mapped[int]
    text: Mapped[str]
    # [{"text": ..., "start_ms": ..., "end_ms": ...}, ...], read only with the segment (OD-16).
    tokens: Mapped[list[dict[str, str | int]]] = mapped_column(JSONB)
