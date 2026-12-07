"""Fixtures for the delivery tests: a migrated database, its sessions, fake chat platforms, and a small library.

No Redis: these tests run delivery jobs' work directly, with their leases
taken in PostgreSQL, as the discovery tests do. Every request goes to a fake
platform; nothing leaves this machine.
"""

import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial

import httpx2
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.accounts.tables import User, UserRole, UserStatus
from n2watch.channels.tables import Subscription, SyncRequest, SyncRun, SyncTrigger
from n2watch.core.database import create_database_engine
from n2watch.core.settings import JobSettings
from n2watch.discovery.windows import SyncWindow
from n2watch.jobs.service import enqueue_job
from n2watch.jobs.tables import JobStage
from n2watch.jobs.worker import run_job
from n2watch.notifications import service as destinations
from n2watch.notifications.credentials import CredentialCipher
from n2watch.notifications.deliveries import deliver, enqueue_deliveries
from n2watch.notifications.platforms import Platform
from n2watch.notifications.tables import NotificationDelivery
from tests.integration.library_support import SeededVideo, add_channel, add_video

Sessions = async_sessionmaker[AsyncSession]

# Made up, in each platform's format; no real bot or webhook.
FIELDS = {
    Platform.TELEGRAM: {
        "bot_token": "123456789:AAExampleExampleExampleExample_-123",
        "chat_id": "-1001234567890",
    },
    Platform.SLACK: {
        "webhook_url": "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/"
        "abcdefghijklmnopqrstuvwx"
    },
    Platform.GOOGLE_CHAT: {
        "webhook_url": "https://chat.googleapis.com/v1/spaces/AAAAexample1/messages"
        "?key=AIzaExampleKey-_0123456789&token=exampleToken-_0123456789%3D"
    },
}
HOSTS = {
    Platform.TELEGRAM: "api.telegram.org",
    Platform.SLACK: "hooks.slack.com",
    Platform.GOOGLE_CHAT: "chat.googleapis.com",
}

SHARED_CHANNEL = "UCsharedchannel000000000"
OTHER_CHANNEL = "UCotherchannel0000000000"


@pytest.fixture
def notification_key() -> SecretStr:
    return SecretStr(Fernet.generate_key().decode())


@pytest.fixture
def job_settings(migrated_database_url: str, notification_key: SecretStr) -> JobSettings:
    return JobSettings(
        database_url=SecretStr(migrated_database_url),
        redis_url=SecretStr("redis://unused.invalid:6379/0"),
        job_max_attempts=3,
        job_retry_base_seconds=1,
        job_retry_max_seconds=1,
        notification_key=notification_key,
    )


@pytest.fixture
async def sessions(job_settings: JobSettings) -> AsyncIterator[Sessions]:
    engine = create_database_engine(job_settings)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def cipher(notification_key: SecretStr) -> CredentialCipher:
    return CredentialCipher(notification_key)


@dataclass
class Platforms:
    """Telegram, Google Chat and Slack, faked: every request is recorded and answered by its host's answer (200 by default)."""

    answers: dict[str, httpx2.Response] = field(default_factory=dict)
    requests: list[httpx2.Request] = field(default_factory=list)

    @property
    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self._handle)

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        answer = self.answers.get(request.url.host, httpx2.Response(200, text="ok"))
        return httpx2.Response(answer.status_code, headers=answer.headers, content=answer.content)

    def sent_to(self, platform: Platform) -> list[str]:
        """The texts sent to the platform, in order."""
        return [
            json.loads(request.content)["text"]
            for request in self.requests
            if request.url.host == HOSTS[platform]
        ]


@pytest.fixture
def platforms() -> Platforms:
    return Platforms()


@dataclass(frozen=True)
class Library:
    """Two users who follow one channel together, and one each of their own, with destinations."""

    first: uuid.UUID
    second: uuid.UUID
    shared_channel: uuid.UUID
    other_channel: uuid.UUID
    subscriptions: dict[tuple[uuid.UUID, uuid.UUID], uuid.UUID]
    """By (user, channel)."""
    destinations: dict[tuple[uuid.UUID, Platform], uuid.UUID]
    """By (user, platform). First has Telegram and Slack; second has Google Chat."""


async def add_user(sessions: Sessions, username: str) -> uuid.UUID:
    async with sessions.begin() as session:
        user_id: uuid.UUID | None = await session.scalar(
            insert(User)
            .values(
                username=username,
                email=f"{username}@example.org",
                password_hash="not a real hash",
                role=UserRole.USER,
                status=UserStatus.ACTIVE,
            )
            .returning(User.id)
        )
    assert user_id is not None
    return user_id


async def follow(
    sessions: Sessions,
    user_id: uuid.UUID,
    channel_id: uuid.UUID,
    first_sync_window: SyncWindow | None = None,
) -> uuid.UUID:
    """A subscription; with a window, its first sync run is on record as discovery leaves it."""
    async with sessions.begin() as session:
        subscription_id: uuid.UUID | None = await session.scalar(
            insert(Subscription)
            .values(user_id=user_id, channel_id=channel_id)
            .returning(Subscription.id)
        )
        assert subscription_id is not None
        if first_sync_window is not None:
            request_id = await session.scalar(
                insert(SyncRequest)
                .values(user_id=user_id, trigger_type=SyncTrigger.INITIAL)
                .returning(SyncRequest.id)
            )
            job_id = await enqueue_job(session, JobStage.NOOP, f"noop:{uuid.uuid4()}")
            await session.execute(
                insert(SyncRun).values(
                    request_id=request_id,
                    user_id=user_id,
                    channel_id=channel_id,
                    subscription_id=subscription_id,
                    job_id=job_id,
                    window_start=first_sync_window.start,
                    window_end=first_sync_window.end,
                )
            )
    return subscription_id


async def add_destination(
    sessions: Sessions, cipher: CredentialCipher, user_id: uuid.UUID, platform: Platform
) -> uuid.UUID:
    async with sessions() as session:
        destination = await destinations.add_destination(
            session, cipher, user_id, platform, f"My {platform.value}", FIELDS[platform]
        )
    return destination.id


async def add_summarised_video(
    sessions: Sessions,
    channel_id: uuid.UUID,
    youtube_video_id: str,
    published_at: datetime | None = None,
) -> uuid.UUID:
    """A video with its transcript, summary and finished processing job, as the pipeline leaves it."""
    async with sessions.begin() as session:
        return await add_video(
            session,
            channel_id,
            SeededVideo(youtube_video_id, "", "ready", "en"),
            published_at or datetime.now(UTC) - timedelta(minutes=10),
        )


@pytest.fixture
async def library(sessions: Sessions, cipher: CredentialCipher) -> Library:
    first = await add_user(sessions, "first")
    second = await add_user(sessions, "second")
    async with sessions.begin() as session:
        shared_channel = await add_channel(session, SHARED_CHANNEL)
        other_channel = await add_channel(session, OTHER_CHANNEL)
    subscriptions = {
        (first, shared_channel): await follow(sessions, first, shared_channel),
        (second, shared_channel): await follow(sessions, second, shared_channel),
        (first, other_channel): await follow(sessions, first, other_channel),
    }
    return Library(
        first=first,
        second=second,
        shared_channel=shared_channel,
        other_channel=other_channel,
        subscriptions=subscriptions,
        destinations={
            (first, Platform.TELEGRAM): await add_destination(
                sessions, cipher, first, Platform.TELEGRAM
            ),
            (first, Platform.SLACK): await add_destination(sessions, cipher, first, Platform.SLACK),
            (second, Platform.GOOGLE_CHAT): await add_destination(
                sessions, cipher, second, Platform.GOOGLE_CHAT
            ),
        },
    )


async def enqueue(sessions: Sessions, video_id: uuid.UUID) -> int:
    """`enqueue_deliveries` in a transaction of its own, as the summary stage would call it."""
    async with sessions.begin() as session:
        return await enqueue_deliveries(session, video_id)


async def deliveries_of(sessions: Sessions, video_id: uuid.UUID) -> list[NotificationDelivery]:
    async with sessions() as session:
        return list(
            await session.scalars(
                select(NotificationDelivery)
                .where(NotificationDelivery.video_id == video_id)
                .order_by(NotificationDelivery.created_at, NotificationDelivery.id)
            )
        )


async def delivery_to(
    sessions: Sessions, video_id: uuid.UUID, destination_id: uuid.UUID
) -> NotificationDelivery:
    async with sessions() as session:
        return (
            await session.scalars(
                select(NotificationDelivery).where(
                    NotificationDelivery.video_id == video_id,
                    NotificationDelivery.destination_id == destination_id,
                )
            )
        ).one()


async def run_delivery(
    sessions: Sessions,
    settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
    job_id: uuid.UUID,
) -> None:
    """Run the delivery job as the worker does: claim, work under its lease, save its outcome."""
    work = partial(deliver, sessions, settings, cipher, transport=platforms.transport)
    await run_job(sessions, settings, job_id, work)
