"""Deliveries: one message about a summarised video to each enabled destination of each user who may see it (FR-16).

`enqueue_deliveries` runs when a video's summary is stored, in the caller's
transaction, and never commits. It creates what is missing: a delivery,
unique per user, video and destination, and its job. So it may be called
again for the same video, for a user who followed the channel since, and
creates only their deliveries (FR-08), with no AI work.

`deliver` is a delivery job's work (`worker_main`). Each delivery is sent by
its own job, so one destination failing is retried alone (AC-20). An attempt

1. reads its delivery under the job's lease and stops if the delivery is
   finished: a repeated job sends nothing, and fails if the delivery failed;
2. checks again that it is still allowed: the destination is on, the user
   still follows the channel with an active account (the access rule), and
   the history policy lets it through (ADR-0018). If not, it records the
   delivery as skipped (AC-22);
3. marks it `sending` and commits, then sends with no transaction open;
4. saves `sent` with the job's success, or records the failure under the
   lease: a permanent one fails the job at once, a retryable one is retried
   after the wait the platform asked for, if it asked.

Delivery is at least once, as FR-08 and §17.7 ask, never exactly once: if
the worker stops after the platform took the message but before step 4 was
saved, the next attempt finds the delivery still `sending`, sends again, and
records that the message may have arrived twice. The checks of step 2 happen
just before sending; a destination turned off in the seconds between them
and the send may still receive that one attempt.
"""

import uuid
from dataclasses import dataclass
from zoneinfo import ZoneInfo

import httpx2
import structlog
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.accounts.tables import User
from nt2w.accounts.timezones import user_timezone
from nt2w.channels.service import video_is_visible_to
from nt2w.channels.tables import Channel, Subscription, SyncRequest, SyncRun, SyncTrigger
from nt2w.core.settings import JobSettings
from nt2w.discovery.windows import Publication, SyncWindow
from nt2w.jobs.service import Lease, PermanentJobError, RetryAfter, enqueue_job, hold_lease
from nt2w.jobs.tables import JobStage
from nt2w.jobs.worker import SaveResult
from nt2w.notifications.credentials import CredentialCipher, UnreadableCredentials
from nt2w.notifications.history import DeliveryKind, delivery_kind
from nt2w.notifications.message import VideoNotice, message_text
from nt2w.notifications.notifier import (
    InvalidDestination,
    PermanentFailure,
    RetryableFailure,
    SendResult,
    Sent,
)
from nt2w.notifications.platforms import Platform, notifier_for
from nt2w.notifications.sending import platform_client, send
from nt2w.notifications.tables import (
    FINISHED_DELIVERY_STATUSES,
    DeliveryStatus,
    NotificationDelivery,
    NotificationDestination,
)
from nt2w.summaries.tables import Summary
from nt2w.videos.tables import Video

logger = structlog.stdlib.get_logger(__name__)

UNREADABLE_CREDENTIALS = (
    "The saved details of this destination can no longer be read: the server's notification "
    "key may have changed. Tell your administrator, or remove the destination and add it again."
)
SENT_AGAIN = (
    "An earlier attempt stopped after it began to send, so this message may have arrived twice."
)


class DeliveryFailed(Exception):
    """The platform could not take the message this time; the job is retried."""


async def enqueue_deliveries(session: AsyncSession, video_id: uuid.UUID) -> int:
    """Create the video's missing deliveries, each with its job, in the caller's transaction; return how many.

    One for each enabled destination of each user the access rule lets see
    the video, carrying its newest summary. A video without a summary gets
    none. Deliveries that exist already are left as they are, whatever their
    status: a video is not announced twice to the same place on purpose.
    """
    video = await session.get(Video, video_id)
    summary_id = await session.scalar(
        select(Summary.id)
        .where(Summary.video_id == video_id)
        .order_by(Summary.created_at.desc(), Summary.id.desc())
        .limit(1)
    )
    if video is None or summary_id is None:
        return 0
    publication = Publication(video.publication_date, video.published_at)

    created = 0
    # In the same order on every call, so that two calls lock rows alike.
    followers = await session.execute(
        select(Subscription.id, Subscription.user_id)
        .where(Subscription.channel_id == video.channel_id)
        .order_by(Subscription.user_id)
    )
    for subscription_id, user_id in followers.all():
        may_see = await session.scalar(
            select(Video.id).where(
                Video.id == video_id, video_is_visible_to(user_id, Video.channel_id)
            )
        )
        if may_see is None:
            continue
        kind = delivery_kind(publication, await _first_sync_window(session, subscription_id))
        # FOR KEY SHARE: a destination being removed waits for the caller's
        # transaction, rather than vanishing under its insert and undoing it.
        destination_ids = await session.scalars(
            select(NotificationDestination.id)
            .where(NotificationDestination.user_id == user_id, NotificationDestination.enabled)
            .order_by(NotificationDestination.id)
            .with_for_update(read=True, key_share=True)
        )
        for destination_id in destination_ids.all():
            delivery_id = await session.scalar(
                insert(NotificationDelivery)
                .values(
                    id=uuid.uuid4(),
                    user_id=user_id,
                    video_id=video_id,
                    destination_id=destination_id,
                    summary_id=summary_id,
                    kind=kind,
                    status=DeliveryStatus.PENDING,
                    attempts=0,
                )
                .on_conflict_do_nothing(index_elements=["user_id", "video_id", "destination_id"])
                .returning(NotificationDelivery.id)
            )
            if delivery_id is None:
                continue
            job_id = await enqueue_job(
                session, JobStage.DELIVERY, f"delivery:{delivery_id}", video_id=video_id
            )
            await session.execute(
                update(NotificationDelivery)
                .where(NotificationDelivery.id == delivery_id)
                .values(job_id=job_id)
            )
            created += 1
    if created:
        logger.info("deliveries queued", video_id=str(video_id), deliveries=created)
    return created


async def _first_sync_window(
    session: AsyncSession, subscription_id: uuid.UUID
) -> SyncWindow | None:
    """The window of the subscription's first initial sync run, if one is on record."""
    first_run = (
        await session.execute(
            select(SyncRun.window_start, SyncRun.window_end)
            .join(SyncRequest, SyncRequest.id == SyncRun.request_id)
            .where(
                SyncRun.subscription_id == subscription_id,
                SyncRequest.trigger_type == SyncTrigger.INITIAL,
            )
            .order_by(SyncRun.window_start)
            .limit(1)
        )
    ).one_or_none()
    return None if first_run is None else SyncWindow(first_run.window_start, first_run.window_end)


@dataclass(frozen=True)
class _Attempt:
    """One attempt at a delivery: what it sends and where, read while the delivery was locked."""

    delivery_id: uuid.UUID
    platform: Platform
    encrypted_credentials: str
    notice: VideoNotice
    timezone: ZoneInfo
    sent_before: bool
    """An earlier attempt began to send and recorded no outcome."""


async def deliver(
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    cipher: CredentialCipher,
    lease: Lease,
    *,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> SaveResult | None:
    """Send the job's delivery, if it is still due and allowed; return what saves it as sent.

    `transport` is a fake platform in tests.

    Raises:
        PermanentJobError: the platform refused for good; the delivery is failed.
        RetryAfter: the platform asked to wait; the delivery is retried no sooner.
        DeliveryFailed: the platform could not take it now; the delivery is retried.
    """
    attempt = await _begin_attempt(sessions, settings, lease)
    if attempt is None:
        return None
    log = logger.bind(
        delivery_id=str(attempt.delivery_id), job_id=str(lease.job_id), platform=attempt.platform
    )
    if attempt.sent_before:
        log.warning("an earlier attempt may have sent this delivery; sending again")

    result = await _send(settings, cipher, attempt, transport)
    if isinstance(result, Sent):

        async def save_sent(session: AsyncSession) -> None:
            await session.execute(
                update(NotificationDelivery)
                .where(NotificationDelivery.id == attempt.delivery_id)
                .values(
                    status=DeliveryStatus.SENT,
                    sent_at=func.now(),
                    last_error=SENT_AGAIN if attempt.sent_before else None,
                )
            )
            log.info("delivery sent")

        return save_sent

    # The jobs module fails a job on its last attempt by the same rule.
    is_last_attempt = lease.attempt >= settings.job_max_attempts
    fails_for_good = isinstance(result, PermanentFailure) or is_last_attempt
    reason = result.reason
    if isinstance(result, RetryableFailure) and is_last_attempt:
        reason = f"{reason} NT2W tried {lease.attempt} times and has stopped trying."
    async with sessions.begin() as session:
        await hold_lease(session, lease)
        await session.execute(
            update(NotificationDelivery)
            .where(NotificationDelivery.id == attempt.delivery_id)
            .values(
                status=DeliveryStatus.FAILED if fails_for_good else DeliveryStatus.PENDING,
                last_error=reason,
            )
        )
    log.warning("delivery not sent", permanent=isinstance(result, PermanentFailure))
    if isinstance(result, PermanentFailure):
        raise PermanentJobError(result.reason)
    if result.retry_after_seconds is not None:
        raise RetryAfter(result.reason, result.retry_after_seconds)
    raise DeliveryFailed(result.reason)


async def _begin_attempt(
    sessions: async_sessionmaker[AsyncSession], settings: JobSettings, lease: Lease
) -> _Attempt | None:
    """Lock the job's delivery and, if it is still due and allowed, mark it `sending` and read the attempt.

    Returns None when there is nothing to send: the delivery is gone (its
    destination was removed) or finished, or it was just recorded as skipped.
    """
    async with sessions.begin() as session:
        await hold_lease(session, lease)
        delivery = await session.scalar(
            select(NotificationDelivery)
            .where(NotificationDelivery.job_id == lease.job_id)
            .with_for_update()
        )
        if delivery is not None and delivery.status == DeliveryStatus.FAILED:
            # Saved as failed by an attempt that stopped before its job was:
            # the job fails too, so that the two agree.
            raise PermanentJobError(delivery.last_error or "The delivery failed.")
        if delivery is None or delivery.status in FINISHED_DELIVERY_STATUSES:
            logger.info("nothing to deliver: removed or finished", job_id=str(lease.job_id))
            return None
        reason_not_to_send = await _reason_not_to_send(session, settings, delivery)
        if reason_not_to_send is not None:
            delivery.status = DeliveryStatus.SKIPPED
            delivery.last_error = reason_not_to_send
            logger.info("delivery skipped", delivery_id=str(delivery.id), kind=delivery.kind)
            return None

        sent_before = delivery.status == DeliveryStatus.SENDING
        delivery.status = DeliveryStatus.SENDING
        delivery.attempts += 1
        row = (
            await session.execute(
                select(NotificationDestination, Video, Channel.name, Summary.summary_text, User)
                .select_from(NotificationDelivery)
                .join(
                    NotificationDestination,
                    NotificationDestination.id == NotificationDelivery.destination_id,
                )
                .join(Video, Video.id == NotificationDelivery.video_id)
                .join(Channel, Channel.id == Video.channel_id)
                .join(Summary, Summary.id == NotificationDelivery.summary_id)
                .join(User, User.id == NotificationDelivery.user_id)
                .where(NotificationDelivery.id == delivery.id)
            )
        ).one()
        destination, video = row.NotificationDestination, row.Video
        return _Attempt(
            delivery_id=delivery.id,
            platform=destination.platform,
            encrypted_credentials=destination.encrypted_credentials,
            notice=VideoNotice(
                title=video.title,
                channel_name=row.name,
                publication=Publication(video.publication_date, video.published_at),
                summary_text=row.summary_text,
                youtube_url=video.youtube_url,
                nt2w_url=_video_page(settings, video.youtube_video_id),
                duration_seconds=video.duration_seconds,
                kind=delivery.kind,
            ),
            timezone=user_timezone(row.User, settings.default_timezone),
            sent_before=sent_before,
        )


async def _reason_not_to_send(
    session: AsyncSession, settings: JobSettings, delivery: NotificationDelivery
) -> str | None:
    """Why the delivery may no longer be sent, in words for its owner; None when it may (AC-22)."""
    destination_enabled = await session.scalar(
        select(NotificationDestination.enabled).where(
            NotificationDestination.id == delivery.destination_id
        )
    )
    if not destination_enabled:
        return "Not sent: the destination was turned off before the message went out."
    may_see = await session.scalar(
        select(Video.id).where(
            Video.id == delivery.video_id,
            video_is_visible_to(delivery.user_id, Video.channel_id),
        )
    )
    if may_see is None:
        return (
            "Not sent: the channel was paused or unfollowed, or the account is not active, "
            "before the message went out."
        )
    if delivery.kind == DeliveryKind.HISTORICAL and not settings.notify_historical:
        return (
            "Not sent: the video is older than the channel's first check, and this server "
            "does not send messages about older videos."
        )
    if delivery.kind == DeliveryKind.INITIAL and not settings.notify_initial_sync:
        return (
            "Not sent: the video was found by the channel's first check, and this server "
            "does not send messages about those."
        )
    return None


async def _send(
    settings: JobSettings,
    cipher: CredentialCipher,
    attempt: _Attempt,
    transport: httpx2.AsyncBaseTransport | None,
) -> SendResult:
    """Build the message for the destination's platform and send it; no transaction is open."""
    try:
        notifier = notifier_for(attempt.platform, cipher.decrypt(attempt.encrypted_credentials))
    except UnreadableCredentials, InvalidDestination:
        logger.warning("notification credentials unreadable", delivery_id=str(attempt.delivery_id))
        return PermanentFailure(UNREADABLE_CREDENTIALS)
    text = message_text(attempt.notice, attempt.timezone, notifier)
    async with platform_client(settings.notification_timeout_seconds, transport) as client:
        return await send(notifier, text, client)


def _video_page(settings: JobSettings, youtube_video_id: str) -> str | None:
    """The video's page in NT2W, when the instance's public address is set (AC-32)."""
    if settings.public_url is None:
        return None
    return f"{str(settings.public_url).rstrip('/')}/videos/{youtube_video_id}"
