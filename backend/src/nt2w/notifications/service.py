"""Each user's notification destinations: the rules, with no HTTP in them (FR-01, FR-02, FR-15).

Destinations are private: every query that reads or changes one has the
user's ID in its WHERE clause, so that another user's destination is
indistinguishable from one that does not exist. Credentials are checked by
the platform's notifier, then stored only encrypted. Each function owns its
transactions; no transaction is open while a platform is asked.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx2
import structlog
from sqlalchemy import Select, SQLColumnExpression, and_, case, delete, or_, select, true, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.channels.service import video_is_visible_to
from nt2w.core.pagination import ListPosition
from nt2w.jobs.tables import JobStatus, ProcessingJob
from nt2w.notifications.credentials import CredentialCipher, UnreadableCredentials
from nt2w.notifications.notifier import (
    InvalidDestination,
    PermanentFailure,
    SendResult,
)
from nt2w.notifications.platforms import Platform, notifier_for
from nt2w.notifications.sending import send
from nt2w.notifications.tables import (
    DeliveryStatus,
    NotificationDelivery,
    NotificationDestination,
)
from nt2w.videos.tables import Video

logger = structlog.stdlib.get_logger(__name__)

TEST_MESSAGE = (
    "NT2W | Test message\n"
    "This destination works. Summaries of new videos from the channels you follow will be sent here."
)


class DestinationNotFound(Exception):
    """No destination of this user has that ID: it does not exist, or it is someone else's."""


async def add_destination(
    session: AsyncSession,
    cipher: CredentialCipher,
    user_id: uuid.UUID,
    platform: Platform,
    name: str,
    fields: Mapping[str, str],
) -> NotificationDestination:
    """Save a new, enabled destination for the user.

    Raises:
        InvalidDestination: the fields are not a destination on that platform.
    """
    notifier = notifier_for(platform, fields)
    destination = NotificationDestination(
        user_id=user_id,
        platform=platform,
        name=name,
        encrypted_credentials=cipher.encrypt(notifier.credentials()),
        credential_hint=notifier.hint(),
    )
    async with session.begin():
        session.add(destination)
        await session.flush()
        # The server's defaults (enabled, created_at), read back.
        await session.refresh(destination)
    return destination


@dataclass(frozen=True)
class DeliveredVideo:
    """The video a message was about."""

    youtube_video_id: str
    title: str | None  # as YouTube gives it; untrusted text


@dataclass(frozen=True)
class LastDelivery:
    """What came of the latest message about a video to a destination that was sent or failed for good (UX-017)."""

    sent: bool
    at: datetime
    reason: str | None
    """Why it was not sent; None when it was."""
    video: DeliveredVideo | None
    """The video, while the user may still see it (UX-073, the access rule); None once they may not."""


STOPPED_UNSURE = (
    "Something unexpected stopped it partway; if it was already being sent, it may have arrived "
    "after all."
)


def _latest_outcome(
    destination_id: SQLColumnExpression[uuid.UUID] | uuid.UUID, user_id: uuid.UUID
) -> Select[Any]:
    """The destination's latest delivery that was sent or will not be sent: its status, time, reason and video.

    The video is joined only where `user_id` may see it, so a video the user
    no longer follows is not named, though its delivery is still theirs.

    Deliveries skipped before sending, and those still on their way, are passed
    over. One whose job failed while it was still pending or sending (its
    worker stopped on the last attempt, say) will not be sent, though nothing
    marked it so: it counts as not sent, with `STOPPED_UNSURE`.
    """
    finished = NotificationDelivery.status.in_([DeliveryStatus.SENT, DeliveryStatus.FAILED])
    job_gave_up = and_(
        NotificationDelivery.status.in_([DeliveryStatus.PENDING, DeliveryStatus.SENDING]),
        ProcessingJob.status == JobStatus.FAILED,
    )
    return (
        select(
            NotificationDelivery.status,
            NotificationDelivery.updated_at,
            case((job_gave_up, STOPPED_UNSURE), else_=NotificationDelivery.last_error).label(
                "reason"
            ),
            Video.youtube_video_id,
            Video.title,
        )
        .outerjoin(ProcessingJob, ProcessingJob.id == NotificationDelivery.job_id)
        .outerjoin(
            Video,
            and_(
                Video.id == NotificationDelivery.video_id,
                video_is_visible_to(user_id, Video.channel_id),
            ),
        )
        .where(NotificationDelivery.destination_id == destination_id, or_(finished, job_gave_up))
        .order_by(NotificationDelivery.updated_at.desc())
        .limit(1)
    )


def _last_delivery(row: Any) -> LastDelivery | None:
    """The outcome in a row holding `_latest_outcome`'s columns; None when the destination has none."""
    if row.status is None:
        return None
    sent = row.status == DeliveryStatus.SENT
    video = (
        None
        if row.youtube_video_id is None
        else DeliveredVideo(youtube_video_id=row.youtube_video_id, title=row.title)
    )
    return LastDelivery(
        sent=sent, at=row.updated_at, reason=None if sent else row.reason, video=video
    )


async def list_destinations(
    session: AsyncSession, user_id: uuid.UUID, limit: int, after: ListPosition | None
) -> list[tuple[NotificationDestination, LastDelivery | None]]:
    """The user's destinations, newest first, starting after a position in that order, each with its last delivery."""
    last = _latest_outcome(NotificationDestination.id, user_id).lateral("last_delivery")
    statement = (
        select(
            NotificationDestination,
            last.c.status,
            last.c.updated_at,
            last.c.reason,
            last.c.youtube_video_id,
            last.c.title,
        )
        .outerjoin(last, true())
        .where(NotificationDestination.user_id == user_id)
        .order_by(NotificationDestination.created_at.desc(), NotificationDestination.id.desc())
        .limit(limit)
    )
    if after is not None:
        statement = statement.where(
            tuple_(NotificationDestination.created_at, NotificationDestination.id)
            < (after.time, after.id)
        )
    async with session.begin():
        rows = (await session.execute(statement)).all()
    return [(row.NotificationDestination, _last_delivery(row)) for row in rows]


async def last_delivery(
    session: AsyncSession, user_id: uuid.UUID, destination_id: uuid.UUID
) -> LastDelivery | None:
    """The latest outcome of the user's destination, as `list_destinations` gives it."""
    statement = _latest_outcome(destination_id, user_id).where(
        NotificationDelivery.user_id == user_id
    )
    async with session.begin():
        row = (await session.execute(statement)).one_or_none()
    return None if row is None else _last_delivery(row)


async def update_destination(
    session: AsyncSession,
    user_id: uuid.UUID,
    destination_id: uuid.UUID,
    *,
    name: str | None = None,
    enabled: bool | None = None,
) -> NotificationDestination:
    """Rename the user's destination, or turn it off (False) or on (True); None leaves a field as it is.

    Raises:
        DestinationNotFound: the user has no destination with that ID.
    """
    async with session.begin():
        destination = await _destination(session, user_id, destination_id)
        if name is not None:
            destination.name = name
        if enabled is not None:
            destination.enabled = enabled
    return destination


async def remove_destination(
    session: AsyncSession, user_id: uuid.UUID, destination_id: uuid.UUID
) -> None:
    """Raises DestinationNotFound: the user has no destination with that ID."""
    async with session.begin():
        removed = await session.scalar(
            delete(NotificationDestination)
            .where(
                NotificationDestination.id == destination_id,
                NotificationDestination.user_id == user_id,
            )
            .returning(NotificationDestination.id)
        )
    if removed is None:
        raise DestinationNotFound


async def send_test_message(
    session: AsyncSession,
    cipher: CredentialCipher,
    client: httpx2.AsyncClient,
    user_id: uuid.UUID,
    destination_id: uuid.UUID,
) -> SendResult:
    """Send the test message to one of the user's destinations, on or off, and say how it went.

    The stored credentials are checked again by the platform's notifier before
    anything is sent, as they were when they were saved.

    Raises:
        DestinationNotFound: the user has no destination with that ID.
    """
    async with session.begin():
        destination = await _destination(session, user_id, destination_id)
    try:
        notifier = notifier_for(
            destination.platform, cipher.decrypt(destination.encrypted_credentials)
        )
    except UnreadableCredentials, InvalidDestination:
        # Most likely the server's key changed, as after restoring a database
        # elsewhere: tell the operator, who can put the old key back.
        logger.warning("notification credentials unreadable", destination_id=str(destination.id))
        return PermanentFailure(
            "The saved details of this destination can no longer be read: the server's "
            "notification key may have changed. Tell your administrator, or remove the "
            "destination and add it again."
        )
    return await send(notifier, TEST_MESSAGE, client)


async def _destination(
    session: AsyncSession, user_id: uuid.UUID, destination_id: uuid.UUID
) -> NotificationDestination:
    destination = await session.scalar(
        select(NotificationDestination).where(
            NotificationDestination.id == destination_id,
            NotificationDestination.user_id == user_id,
        )
    )
    if destination is None:
        raise DestinationNotFound
    return destination
