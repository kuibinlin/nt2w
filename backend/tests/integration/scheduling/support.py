"""Rows to start from, a fake upload source and small readers for the scheduler and manual sync tests."""

import uuid
from collections.abc import Sequence
from datetime import datetime, time
from functools import partial
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.accounts.tables import User, UserRole, UserStatus
from n2watch.channels.sync_job import run_sync
from n2watch.channels.tables import Channel, Subscription, SyncRequest, SyncRun
from n2watch.core.settings import JobSettings
from n2watch.discovery.sources import Upload, UploadList, UploadSource
from n2watch.discovery.windows import Publication
from n2watch.jobs.worker import run_job
from n2watch.scheduling.tables import Schedule

Sessions = async_sessionmaker[AsyncSession]


class FakeSource:
    """An upload source that answers from a list, and counts the questions."""

    def __init__(self, uploads: Sequence[Upload], failure: Exception | None = None) -> None:
        self.uploads = list(uploads)
        self.failure = failure
        self.asked: list[datetime] = []

    async def uploads_since(self, youtube_channel_id: str, since: datetime) -> UploadList:
        self.asked.append(since)
        if self.failure is not None:
            raise self.failure
        return UploadList(list(self.uploads), complete=True)


def upload(video_id: str, published_at: datetime) -> Upload:
    return Upload(video_id, f"Video {video_id}", Publication.exact(published_at))


async def database_now(sessions: Sessions) -> datetime:
    async with sessions() as session:
        now: datetime | None = await session.scalar(select(func.now()))
    assert now is not None
    return now


async def add_user(
    sessions: Sessions,
    username: str,
    status: UserStatus = UserStatus.ACTIVE,
    *,
    timezone: str | None = None,
) -> uuid.UUID:
    """An account; with no `timezone`, it has the operator's default."""
    async with sessions.begin() as session:
        user = User(
            username=username,
            email=f"{username}@example.invalid",
            password_hash="not a real hash",
            role=UserRole.USER,
            status=status,
            timezone=timezone,
        )
        session.add(user)
    return user.id


async def add_channel(sessions: Sessions, youtube_channel_id: str) -> uuid.UUID:
    async with sessions.begin() as session:
        channel = Channel(
            youtube_channel_id=youtube_channel_id, name=f"Channel {youtube_channel_id}"
        )
        session.add(channel)
    return channel.id


async def add_subscription(
    sessions: Sessions,
    user_id: uuid.UUID,
    channel_id: uuid.UUID,
    watermark: datetime | None,
    *,
    enabled: bool = True,
) -> uuid.UUID:
    """A subscription whose first sync finished at `watermark`, or has not finished when None."""
    async with sessions.begin() as session:
        subscription = Subscription(
            user_id=user_id,
            channel_id=channel_id,
            enabled=enabled,
            initial_sync_completed_at=watermark,
            last_successful_discovery_at=watermark,
        )
        session.add(subscription)
    return subscription.id


async def set_schedule(
    sessions: Sessions,
    user_id: uuid.UUID,
    next_run_at: datetime | None,
    *,
    check_times: Sequence[time] = (time(8), time(12), time(20)),
    enabled: bool = True,
) -> None:
    async with sessions.begin() as session:
        await session.merge(
            Schedule(
                id=await session.scalar(select(Schedule.id).where(Schedule.user_id == user_id))
                or uuid.uuid4(),
                user_id=user_id,
                check_times=list(check_times),
                enabled=enabled,
                next_run_at=next_run_at,
            )
        )


async def load(sessions: Sessions, table: Any, row_id: uuid.UUID) -> Any:
    async with sessions() as session:
        return await session.get_one(table, row_id)


async def runs_of(sessions: Sessions, user_id: uuid.UUID) -> list[SyncRun]:
    async with sessions() as session:
        return list(
            await session.scalars(
                select(SyncRun).where(SyncRun.user_id == user_id).order_by(SyncRun.started_at)
            )
        )


async def requests_of(sessions: Sessions, user_id: uuid.UUID) -> list[SyncRequest]:
    async with sessions() as session:
        return list(
            await session.scalars(
                select(SyncRequest)
                .where(SyncRequest.user_id == user_id)
                .order_by(SyncRequest.created_at)
            )
        )


async def run_discovery(
    sessions: Sessions, settings: JobSettings, job_id: uuid.UUID, source: UploadSource
) -> None:
    """One delivery of a discovery job's message to a worker."""
    await run_job(sessions, settings, job_id, partial(run_sync, sessions, settings, [source]))
