"""Audit events: a record of administrative and security changes to accounts (spec section 17.2)."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.accounts.tables import AuditAction, AuditEvent, User


def record_audit_event(
    session: AsyncSession,
    actor: User,
    action: AuditAction,
    target_id: uuid.UUID,
    details: dict[str, str] | None = None,
) -> None:
    """Add the event to the caller's transaction, so that it is kept exactly when the change is.

    `details` says what changed (a role, a status); never a password, hash or token.
    """
    session.add(
        AuditEvent(
            actor_user_id=actor.id, action=action, target_id=target_id, details=details or {}
        )
    )
