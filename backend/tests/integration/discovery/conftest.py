"""Fixtures for the discovery and initial sync tests: a migrated database and its sessions.

No Redis: these tests run jobs' work directly, with their leases taken in PostgreSQL.
"""

from collections.abc import AsyncIterator

import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.core.database import create_database_engine
from n2watch.core.settings import JobSettings


@pytest.fixture
def job_settings(migrated_database_url: str) -> JobSettings:
    return JobSettings(
        database_url=SecretStr(migrated_database_url),
        redis_url=SecretStr("redis://unused.invalid:6379/0"),
        job_max_attempts=3,
    )


@pytest.fixture
async def sessions(job_settings: JobSettings) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_database_engine(job_settings)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()
