"""Fixtures for the operations tests: a migrated database, its sessions, a notification key and fake chat platforms."""

from collections.abc import AsyncIterator

import httpx2
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from nt2w.core.database import create_database_engine
from nt2w.core.settings import Settings
from nt2w.notifications.credentials import CredentialCipher
from nt2w.notifications.sending import platform_client
from tests.integration.notifications.support import Platforms, Sessions


@pytest.fixture
def notification_key() -> SecretStr:
    return SecretStr(Fernet.generate_key().decode())


@pytest.fixture
def settings(migrated_database_url: str, notification_key: SecretStr) -> Settings:
    return Settings(
        database_url=SecretStr(migrated_database_url), notification_key=notification_key
    )


@pytest.fixture
async def sessions(settings: Settings) -> AsyncIterator[Sessions]:
    engine = create_database_engine(settings)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def cipher(notification_key: SecretStr) -> CredentialCipher:
    return CredentialCipher(notification_key)


@pytest.fixture
def platforms() -> Platforms:
    return Platforms()


@pytest.fixture
async def platform_http(platforms: Platforms) -> AsyncIterator[httpx2.AsyncClient]:
    """The client alerts are sent with, as the scheduler makes it, to the fake platforms."""
    async with platform_client(5, platforms.transport) as client:
        yield client
