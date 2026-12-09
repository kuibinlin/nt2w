"""What the purge tests share: accounts, a channel with everything that hangs off it, and its rows counted.

`seed_channel` gives a channel what following it for a while leaves behind: a
processed video (transcript, summary, a notification delivery), a video still
queued, their jobs with outbox events, and a sync run with its request and
discovery job. Its follower, if any, is up to the test.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.accounts.tables import User, UserRole, UserStatus
from nt2w.channels.tables import SyncRequest, SyncRun, SyncStatus, SyncTrigger
from nt2w.jobs.service import enqueue_job
from nt2w.jobs.tables import JobStage, ProcessingJob
from nt2w.notifications.history import DeliveryKind
from nt2w.notifications.tables import (
    DeliveryStatus,
    NotificationDelivery,
    NotificationDestination,
)
from nt2w.summaries.tables import Summary
from tests.integration.jobs.harness import wait_until
from tests.integration.library_support import SeededVideo, add_channel, add_video

Sessions = async_sessionmaker[AsyncSession]

# Made-up YouTube channel IDs: "UC" and 22 more characters.
UNFOLLOWED_CHANNEL = "UCunfollowedchannel00000"
FOLLOWED_CHANNEL = "UCfollowedchannel0000000"


async def add_account(sessions: Sessions, username: str, role: UserRole = UserRole.USER) -> User:
    """An active account, as its own session would load it."""
    async with sessions.begin() as session:
        user = User(
            username=username,
            email=f"{username}@example.invalid",
            password_hash="not a real hash",
            role=role,
            status=UserStatus.ACTIVE,
        )
        session.add(user)
    return user


@dataclass(frozen=True)
class SeededChannel:
    id: uuid.UUID
    youtube_channel_id: str
    video_ids: list[uuid.UUID]
    job_ids: list[uuid.UUID]
    """Every job of its videos and its sync run."""
    request_id: uuid.UUID
    """The sync request whose only run is on this channel."""


async def seed_channel(
    sessions: Sessions, youtube_channel_id: str, user_id: uuid.UUID
) -> SeededChannel:
    """A channel with two videos and everything their processing and a check of it left behind."""
    now = datetime.now(UTC)
    prefix = youtube_channel_id[2:7]
    async with sessions.begin() as session:
        channel_id = await add_channel(session, youtube_channel_id)
        processed = await add_video(
            session,
            channel_id,
            SeededVideo(f"{prefix}Ready1", youtube_channel_id, "ready", "en"),
            now,
        )
        queued = await add_video(
            session,
            channel_id,
            SeededVideo(f"{prefix}Queue1", youtube_channel_id, "queued", "en"),
            now,
        )
        await _add_delivery(session, user_id, processed)
        request_id = await add_sync_request(session, user_id)
        await add_sync_run(session, request_id, user_id, channel_id)
        job_ids = list(
            await session.scalars(
                select(ProcessingJob.id).where(ProcessingJob.video_id.in_([processed, queued]))
            )
        ) + list(
            await session.scalars(select(SyncRun.job_id).where(SyncRun.channel_id == channel_id))
        )
    return SeededChannel(channel_id, youtube_channel_id, [processed, queued], job_ids, request_id)


async def add_sync_request(session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    request_id: uuid.UUID | None = await session.scalar(
        insert(SyncRequest)
        .values(user_id=user_id, trigger_type=SyncTrigger.SCHEDULED)
        .returning(SyncRequest.id)
    )
    assert request_id is not None
    return request_id


async def add_sync_run(
    session: AsyncSession, request_id: uuid.UUID, user_id: uuid.UUID, channel_id: uuid.UUID
) -> None:
    """A run of the request on the channel, pending, with its own discovery job."""
    job_id = await enqueue_job(session, JobStage.DISCOVERY, f"discovery:test:{uuid.uuid4()}")
    window_end = datetime.now(UTC)
    await session.execute(
        insert(SyncRun).values(
            request_id=request_id,
            user_id=user_id,
            channel_id=channel_id,
            job_id=job_id,
            window_start=window_end - timedelta(days=3),
            window_end=window_end,
            status=SyncStatus.PENDING,
        )
    )


async def _add_delivery(session: AsyncSession, user_id: uuid.UUID, video_id: uuid.UUID) -> None:
    """A destination of the user's, and a pending delivery of the video's summary to it, with its job."""
    destination_id = await session.scalar(
        insert(NotificationDestination)
        .values(
            user_id=user_id,
            platform="telegram",
            name="Phone",
            encrypted_credentials="not really encrypted",
            credential_hint="…1234",
        )
        .returning(NotificationDestination.id)
    )
    summary_id = await session.scalar(select(Summary.id).where(Summary.video_id == video_id))
    delivery_id = uuid.uuid4()
    job_id = await enqueue_job(
        session, JobStage.DELIVERY, f"delivery:{delivery_id}", video_id=video_id
    )
    await session.execute(
        insert(NotificationDelivery).values(
            id=delivery_id,
            user_id=user_id,
            video_id=video_id,
            destination_id=destination_id,
            summary_id=summary_id,
            job_id=job_id,
            kind=DeliveryKind.NEW,
            status=DeliveryStatus.PENDING,
            attempts=0,
        )
    )


# The rows that hang off a channel, by table; each query takes the channel's
# ID, its videos' IDs and its jobs' IDs.
_ROWS_OF_A_CHANNEL = {
    "channels": "SELECT count(*) FROM channels WHERE id = :channel_id",
    "videos": "SELECT count(*) FROM videos WHERE id = ANY(:video_ids)",
    "transcript_segments": "SELECT count(*) FROM transcript_segments WHERE video_id = ANY(:video_ids)",
    "summaries": "SELECT count(*) FROM summaries WHERE video_id = ANY(:video_ids)",
    "notification_deliveries": (
        "SELECT count(*) FROM notification_deliveries WHERE video_id = ANY(:video_ids)"
    ),
    "processing_jobs": "SELECT count(*) FROM processing_jobs WHERE id = ANY(:job_ids)",
    "outbox_events": "SELECT count(*) FROM outbox_events WHERE job_id = ANY(:job_ids)",
    "sync_history": "SELECT count(*) FROM sync_history WHERE channel_id = :channel_id",
}


async def rows_of(sessions: Sessions, channel: SeededChannel) -> dict[str, int]:
    """How many rows each table holds of the channel and what hangs off it."""
    parameters = {
        "channel_id": channel.id,
        "video_ids": channel.video_ids,
        "job_ids": channel.job_ids,
    }
    async with sessions() as session:
        return {
            table: (await session.scalar(text(query), parameters)) or 0
            for table, query in _ROWS_OF_A_CHANNEL.items()
        }


async def count(sessions: Sessions, query: str, **parameters: object) -> int:
    async with sessions() as session:
        return (await session.scalar(text(query), parameters)) or 0


async def wait_for_lock_waits(sessions: Sessions, waiting: int) -> None:
    """Wait until this many sessions of the test's database are waiting for a lock."""

    async def enough_are_waiting() -> bool:
        return (
            await count(
                sessions,
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE datname = current_database() AND wait_event_type = 'Lock'",
            )
            >= waiting
        )

    await wait_until(enough_are_waiting)
