"""Messages to administrators: one text to every enabled destination of every active administrator (ADR-0021).

Alerts are sent this way (`operations/alerts.py`). The destinations are an
administrator's own, added on the Notifications page like anyone's; they are
sent through the same adapters and the same checks as summaries
(`sending.send`): the platform's own host only, no redirects, a bounded wait.
The destinations are read in a short transaction, and sent to with none open.
"""

import uuid
from dataclasses import dataclass

import httpx2
import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.accounts.tables import User, UserRole, UserStatus
from nt2w.notifications.credentials import CredentialCipher, UnreadableCredentials
from nt2w.notifications.notifier import InvalidDestination, RetryableFailure, Sent
from nt2w.notifications.platforms import notifier_for
from nt2w.notifications.sending import send
from nt2w.notifications.tables import NotificationDestination

logger = structlog.stdlib.get_logger(__name__)

# The destinations messages to administrators go to; the query joins `users`.
_ADMINISTRATORS_DESTINATIONS = (
    User.role == UserRole.ADMIN,
    User.status == UserStatus.ACTIVE,
    NotificationDestination.enabled,
)


@dataclass(frozen=True)
class Reach:
    """How one message to administrators went."""

    sent: int
    """Destinations that took it."""
    failed_for_now: int
    """Destinations that failed for a reason that may pass: unreachable, slow or busy."""


async def notify_administrators(
    sessions: async_sessionmaker[AsyncSession],
    cipher: CredentialCipher,
    client: httpx2.AsyncClient,
    text: str,
) -> Reach:
    """Send `text`, our own plain text, to every enabled destination of every active administrator.

    A destination that fails is logged and the rest are still sent to: one
    administrator's broken webhook must not silence the others. Nothing is
    retried here; the caller decides when to send again.
    """
    async with sessions() as session:
        destinations = (
            await session.execute(
                select(
                    NotificationDestination.id,
                    NotificationDestination.platform,
                    NotificationDestination.encrypted_credentials,
                )
                .join(User, User.id == NotificationDestination.user_id)
                .where(*_ADMINISTRATORS_DESTINATIONS)
                .order_by(NotificationDestination.id)
            )
        ).all()

    sent = failed_for_now = 0
    for destination in destinations:
        log = logger.bind(destination_id=str(destination.id), platform=destination.platform)
        try:
            notifier = notifier_for(
                destination.platform, cipher.decrypt(destination.encrypted_credentials)
            )
        except UnreadableCredentials, InvalidDestination:
            log.warning("message to an administrator not sent: credentials unreadable")
            continue
        result = await send(notifier, notifier.escaped(text), client)
        if isinstance(result, Sent):
            sent += 1
            continue
        if isinstance(result, RetryableFailure):
            failed_for_now += 1
        # The reason is written for people and holds no secret (`sending.py`).
        log.warning("message to an administrator not sent", reason=result.reason)
    return Reach(sent, failed_for_now)


async def administrator_destination_count(session: AsyncSession, user_id: uuid.UUID) -> int:
    """How many of this user's destinations `notify_administrators` sends to.

    Zero unless the user is an active administrator; the Admin jobs page says
    so to an administrator who would receive no alert.
    """
    count = await session.scalar(
        select(func.count())
        .select_from(NotificationDestination)
        .join(User, User.id == NotificationDestination.user_id)
        .where(NotificationDestination.user_id == user_id, *_ADMINISTRATORS_DESTINATIONS)
    )
    return count or 0
