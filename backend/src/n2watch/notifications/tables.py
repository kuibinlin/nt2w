"""The notification tables (spec section 10): each user's destinations, and the deliveries made to them.

A destination is one user's own place to be notified. The credentials (a bot
token and chat ID, or a webhook URL) are stored only encrypted
(`credentials.py`), with a hint that shows no secret beside them.

A delivery is one message about one video to one destination of one user,
and what came of it (FR-16). There is at most one per user, video and
destination, so that a video is never announced twice to the same place on
purpose; `deliveries.py` creates and sends them.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, ForeignKey, Index, UniqueConstraint, func, text, true
from sqlalchemy.orm import Mapped, mapped_column

from n2watch.core.database import Base
from n2watch.notifications.history import DeliveryKind
from n2watch.notifications.platforms import Platform

MAX_NAME_LENGTH = 80


def _stored_as_values(enum: type[StrEnum], name: str) -> Enum:
    """Text checked against the values, not a PostgreSQL enum type, which is harder to change."""
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda members: [member.value for member in members],
    )


class NotificationDestination(Base):
    __tablename__ = "notification_destinations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    platform: Mapped[Platform] = mapped_column(_stored_as_values(Platform, "notification_platform"))
    name: Mapped[str]
    """The user's own name for it: "Family chat"."""
    encrypted_credentials: Mapped[str]
    credential_hint: Mapped[str]
    """Recognisable without the secret: "Webhook ending …wxyz"."""
    enabled: Mapped[bool] = mapped_column(server_default=true())
    """False while the user has turned it off: kept, but sent nothing."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DeliveryStatus(StrEnum):
    PENDING = "pending"
    """Waiting for its job: the first attempt, or a retry."""
    SENDING = "sending"
    """An attempt began to send and has not recorded its outcome.

    Found by a later attempt, it means the earlier one stopped in between: the
    platform may or may not have the message (FR-08: at least once).
    """
    SENT = "sent"
    FAILED = "failed"
    """Refused for good by the platform, or still failing after the last attempt; `last_error` says why."""
    SKIPPED = "skipped"
    """Not sent: no longer allowed when its turn came, or held back by the history policy; `last_error` says why."""


FINISHED_DELIVERY_STATUSES = (DeliveryStatus.SENT, DeliveryStatus.FAILED, DeliveryStatus.SKIPPED)


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint("user_id", "video_id", "destination_id"),
        # Each destination's latest outcome, for the Notifications page.
        Index(
            "ix_notification_deliveries_destination_outcome",
            "destination_id",
            "updated_at",
            postgresql_where=text("status IN ('sent', 'failed')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    destination_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notification_destinations.id", ondelete="CASCADE")
    )
    """Removing a destination removes its deliveries; a job left for one then finds nothing to send."""
    summary_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("summaries.id", ondelete="CASCADE"))
    """The summary the message carries."""
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("processing_jobs.id"), unique=True)
    """The job that sends it, written in the transaction that creates the delivery; the job finds its delivery by this."""
    kind: Mapped[DeliveryKind] = mapped_column(_stored_as_values(DeliveryKind, "delivery_kind"))
    status: Mapped[DeliveryStatus] = mapped_column(
        _stored_as_values(DeliveryStatus, "delivery_status"), default=DeliveryStatus.PENDING
    )
    attempts: Mapped[int] = mapped_column(default=0)
    """Attempts that began to send."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None]
    """Why it was not sent, or why the last attempt failed, in words for people and without any secret."""
