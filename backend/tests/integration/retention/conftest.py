"""Fixtures for the purge tests: a migrated database and its sessions.

No Redis: jobs' work runs here directly through `run_job`, under leases taken
in PostgreSQL. A heartbeat of one second lets a worker notice quickly that its
job was purged.
"""

from collections.abc import AsyncIterator

import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.core.database import create_database_engine
from nt2w.core.settings import JobSettings


@pytest.fixture
def job_settings(migrated_database_url: str) -> JobSettings:
    return JobSettings(
        database_url=SecretStr(migrated_database_url),
        redis_url=SecretStr("redis://unused.invalid:6379/0"),
        job_lease_seconds=30,
        job_heartbeat_seconds=1,
        job_max_attempts=3,
    )


@pytest.fixture
async def sessions(job_settings: JobSettings) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_database_engine(job_settings)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()
