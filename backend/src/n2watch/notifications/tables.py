"""The notification_destinations table: each user's own places to be notified (spec section 10).

The specification's data model calls it notification_settings; it is named
after what a row is, as the API names it. The credentials (a bot token and
chat ID, or a webhook URL) are stored only encrypted (`credentials.py`), with a
hint that shows no secret beside them.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, func, true
from sqlalchemy.orm import Mapped, mapped_column

from n2watch.core.database import Base
from n2watch.notifications.platforms import Platform

MAX_NAME_LENGTH = 80


class NotificationDestination(Base):
    __tablename__ = "notification_destinations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # Text checked against the values, not a PostgreSQL enum type, which is harder to change.
    platform: Mapped[Platform] = mapped_column(
        Enum(
            Platform,
            name="notification_platform",
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda members: [member.value for member in members],
        )
    )
    name: Mapped[str]
    """The user's own name for it: "Family chat"."""
    encrypted_credentials: Mapped[str]
    credential_hint: Mapped[str]
    """Recognisable without the secret: "Webhook ending …wxyz"."""
    enabled: Mapped[bool] = mapped_column(server_default=true())
    """False while the user has turned it off: kept, but sent nothing."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
