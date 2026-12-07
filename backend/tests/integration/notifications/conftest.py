"""Fixtures for the delivery tests: a migrated database, its sessions, fake chat platforms, and a small library."""

from collections.abc import AsyncIterator

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from n2watch.core.database import create_database_engine
from n2watch.core.settings import JobSettings
from n2watch.notifications.credentials import CredentialCipher
from n2watch.notifications.platforms import Platform
from tests.integration.library_support import add_channel
from tests.integration.notifications.support import (
    OTHER_CHANNEL,
    SHARED_CHANNEL,
    Library,
    Platforms,
    Sessions,
    add_destination,
    add_user,
    follow,
)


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


@pytest.fixture
def platforms() -> Platforms:
    return Platforms()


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
