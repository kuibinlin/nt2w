"""Fixtures for the scheduler and manual sync tests: a migrated database and its sessions.

No Redis: discovery jobs' work runs here directly, under leases taken in
PostgreSQL, with fake upload sources at YouTube's edge (`support.py`).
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
