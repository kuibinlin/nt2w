"""The summaries table (spec §10): one summary per video, language and configuration, shared by every user."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from n2watch.core.database import Base


class Summary(Base):
    """A complete summary. A row exists only once its summary is written; there is no other state.

    Progress, attempts and errors belong to the summary stage's job, not to this
    table, which is why the `status` of spec §10 is not a column (WI-012).
    """

    __tablename__ = "summaries"
    __table_args__ = (
        # FR-08: never summarise again what is already summarised.
        UniqueConstraint("video_id", "language", "configuration_key"),
        CheckConstraint("language IN ('en', 'zh')", name="language"),
        CheckConstraint("summary_text <> ''", name="summary_text_not_empty"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # videos.id. Its foreign key is added when the videos table is merged (WI-012 Follow-ups).
    video_id: Mapped[uuid.UUID]
    language: Mapped[str] = mapped_column(String(16))
    configuration_key: Mapped[str]
    summary_text: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
