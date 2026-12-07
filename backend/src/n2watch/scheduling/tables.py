"""The schedules table (spec section 10): when each user's channels are checked.

A schedule is the user's own, one per user: daily check times in the user's
time zone, or an interval in minutes, and the moment of its next check. A
user who never saved one has a row the scheduler wrote, marked as the
operator's default, which follows the default's times when the operator
changes them.
"""

import uuid
from datetime import datetime, time

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Time,
    false,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from n2watch.core.database import Base


class Schedule(Base):
    __tablename__ = "schedules"
    __table_args__ = (
        CheckConstraint(
            "(interval_minutes IS NULL) <> (cardinality(check_times) = 0)",
            name="times_or_interval",
        ),
        CheckConstraint("interval_minutes > 0", name="interval_positive"),
        # The scheduler's question each tick: which enabled schedules are due?
        Index("ix_schedules_next_run_at", "next_run_at", postgresql_where=text("enabled")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    check_times: Mapped[list[time]] = mapped_column(
        ARRAY(Time()), server_default=text("'{}'"), default=list
    )
    """Local times of day, in order, in the user's time zone; empty when an interval is set."""
    interval_minutes: Mapped[int | None]
    """Check this often instead of at set times."""
    enabled: Mapped[bool] = mapped_column(server_default=true(), default=True)
    """False while the user has paused automatic checks; the times are kept."""
    is_default: Mapped[bool] = mapped_column(server_default=false(), default=False)
    """Written by the scheduler, not saved by the user: the operator's default times apply."""
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When the scheduler next checks; None while paused."""
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
