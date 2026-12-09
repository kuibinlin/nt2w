"""The operations tables: when each background service last showed it was alive, and the alerts raised (WI-026, ADR-0021)."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from nt2w.core.database import Base


class Heartbeat(Base):
    """One row per background service: the last time it did its work."""

    __tablename__ = "heartbeats"

    service: Mapped[str] = mapped_column(Text, primary_key=True)
    """Which service, such as "scheduler"."""
    beat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Alert(Base):
    """A condition that was found true, from when it was raised until it cleared.

    At most one alert per condition and subject is open at a time; when the
    condition is found true again after it cleared, a new alert is raised.
    """

    __tablename__ = "alerts"
    __table_args__ = (
        Index(
            "uq_alerts_open_condition_subject",
            "condition",
            "subject",
            unique=True,
            postgresql_where=text("resolved_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    condition: Mapped[str] = mapped_column(Text)
    """The name the condition is registered under, such as "disk_free"."""
    subject: Mapped[str] = mapped_column(Text)
    """What the condition found true is about, such as a stage; empty when it is about the whole instance."""
    message: Mapped[str] = mapped_column(Text)
    """What was found, with its value and threshold, in words for administrators; the latest check's."""
    raised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    """The latest check that found the condition true."""
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When a notice to administrators was last claimed and tried; empty until the first."""
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When a check closed it, the condition clear for `NT2W_ALERT_CLEAR_MINUTES`; empty while open."""
