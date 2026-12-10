"""The users, sessions and audit_events tables (spec section 10)."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nt2w.core.database import Base

# How much earlier than a moment a playback link starts (FR-13, FR-14), in seconds.
DEFAULT_LEAD_IN_SECONDS = 3
MAX_LEAD_IN_SECONDS = 30
# Longer than any name in the tz database ("America/Argentina/ComodRivadavia" is 32).
MAX_TIMEZONE_LENGTH = 64


class UserRole(StrEnum):
    ADMIN = "admin"
    USER = "user"


class UserStatus(StrEnum):
    """Only an active account may sign in or keep a session (FR-01)."""

    PENDING = "pending"
    ACTIVE = "active"
    REJECTED = "rejected"
    SUSPENDED = "suspended"


def _stored_as_values(enum: type[StrEnum], name: str, length: int = 16) -> Enum:
    """Text checked against the enum's values, not a PostgreSQL enum type, which is harder to change."""
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [member.value for member in members],
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        # Usernames are stored in lower case, so the plain unique constraint is
        # case-insensitive; emails keep the case they were given.
        CheckConstraint("username = lower(username)", name="username_lower_case"),
        CheckConstraint(
            f"lead_in_seconds BETWEEN 0 AND {MAX_LEAD_IN_SECONDS}", name="lead_in_seconds_range"
        ),
        Index("uq_users_email_lower_case", text("lower(email)"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(unique=True)
    email: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[UserRole] = mapped_column(_stored_as_values(UserRole, "user_role"))
    status: Mapped[UserStatus] = mapped_column(_stored_as_values(UserStatus, "user_status"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    must_change_password: Mapped[bool] = mapped_column(server_default=false())
    """Set when an administrator chose the password; cleared when its owner changes it."""
    timezone: Mapped[str | None] = mapped_column(String(MAX_TIMEZONE_LENGTH))
    """The user's IANA time zone; None until they choose one, and the operator's default applies."""
    lead_in_seconds: Mapped[int] = mapped_column(server_default=text(str(DEFAULT_LEAD_IN_SECONDS)))
    """How many seconds before a moment the user's playback links start."""


class UserSession(Base):
    """A signed-in browser. Only the SHA-256 of its token is stored, never the token."""

    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditAction(StrEnum):
    ACCOUNT_CREATED = "account_created"
    ACCOUNT_APPROVED = "account_approved"
    ACCOUNT_REJECTED = "account_rejected"
    ACCOUNT_SUSPENDED = "account_suspended"
    ACCOUNT_REACTIVATED = "account_reactivated"
    ROLE_CHANGED = "role_changed"
    PASSWORD_RESET = "password_reset"
    PASSWORD_CHANGED = "password_changed"
    CHANNEL_PURGED = "channel_purged"
    """An unreferenced channel and its content were deleted (ADR-0019); the target is the channel."""


class AuditEvent(Base):
    """Who did what to which account or channel, and when (spec section 17.2).

    `details` holds only what was changed, such as a role or a status: never a
    password, a hash or a token. The specification calls it metadata, a name
    SQLAlchemy reserves.
    """

    __tablename__ = "audit_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[AuditAction] = mapped_column(
        _stored_as_values(AuditAction, "audit_action", length=32)
    )
    target_id: Mapped[uuid.UUID]
    """The account acted on; for `channel_purged`, the channel, whose row is gone.

    No foreign key, so that the event outlives what it names.
    """
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    details: Mapped[dict[str, str]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
