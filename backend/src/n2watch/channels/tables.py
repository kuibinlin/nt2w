"""The channels and subscriptions tables (spec section 10).

A channel is shared: one row per YouTube channel, however many people follow
it. A subscription is one user's own: who follows which channel, and whether
they have paused it.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint, func, true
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
    """Set once the first sync's discovery has succeeded (FR-04, roadmap M2 slice 4)."""

    # Loaded only when a query asks for it (joinedload): an async session cannot
    # load it later behind the code's back.
    channel: Mapped[Channel] = relationship(lazy="raise")
