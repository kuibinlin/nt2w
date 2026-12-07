"""The channels, subscriptions and sync history tables (spec section 10).

A channel is shared: one row per YouTube channel, however many people follow
it. A subscription is one user's own: who follows which channel, and whether
they have paused it. A sync run is one user's request to discover a channel's
uploads in a window of time, and what came of it.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from n2watch.core.database import Base


class Channel(Base):
    __tablename__ = "channels"
    __table_args__ = (
        CheckConstraint(
            "youtube_channel_id ~ '^UC[0-9A-Za-z_-]{22}$'", name="youtube_channel_id_format"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    youtube_channel_id: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str | None]
    """As YouTube gives it. Unknown for a channel added by its ID until discovery reads it."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Subscription(Base):
    __tablename__ = "subscriptions"
    __table_args__ = (UniqueConstraint("user_id", "channel_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    enabled: Mapped[bool] = mapped_column(server_default=true())
    """False while the user has paused it: kept, but not checked for new videos."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    initial_sync_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Set once the first sync's discovery has succeeded (FR-04)."""
    last_successful_discovery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """The watermark (FR-05, §17.4): the end of the latest successful run's window, never moved backwards.

    An initial sync covers only its three dates before it; the scheduler
    (M2 slice 5) discovers from it onwards.
    """

    # Loaded only when a query asks for it (joinedload): an async session cannot
    # load it later behind the code's back.
    channel: Mapped[Channel] = relationship(lazy="raise")


class SyncTrigger(StrEnum):
    INITIAL = "initial"
    """The three local calendar dates ending when the user followed the channel (FR-04)."""


class SyncStatus(StrEnum):
    PENDING = "pending"
    """Waiting for its discovery job, or being retried."""
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    """Its job's last attempt failed; `last_error` says why."""
    CANCELLED = "cancelled"
    """The subscription was paused or removed before discovery ran."""


def _stored_as_values(enum: type[StrEnum], name: str) -> Enum:
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda members: [member.value for member in members],
    )


class SyncRun(Base):
    """One run of discovery for one user's subscription, over a window frozen when it was asked for.

    The window is start inclusive, end exclusive, in UTC (FR-04). The user and
    channel stay recorded if the subscription is removed.
    """

    __tablename__ = "sync_history"
    __table_args__ = (CheckConstraint("window_start < window_end", name="window_not_empty"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id"))
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="SET NULL"), index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("processing_jobs.id"), unique=True)
    """The discovery job that runs it; the job finds its run by this."""
    trigger_type: Mapped[SyncTrigger] = mapped_column(
        _stored_as_values(SyncTrigger, "sync_trigger")
    )
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[SyncStatus] = mapped_column(
        _stored_as_values(SyncStatus, "sync_status"), default=SyncStatus.PENDING
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovered_count: Mapped[int | None]
    """Eligible uploads found in the window, new or already known; set on success."""
    last_error: Mapped[str | None]
