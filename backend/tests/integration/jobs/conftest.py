"""Fixtures for the queue tests: a migrated database, its sessions, and Redis streams of their own."""

import uuid
from collections.abc import AsyncIterator

import pytest
from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.core.database import create_database_engine
from n2watch.core.settings import JobSettings
from n2watch.jobs.broker import job_stream
from n2watch.jobs.tables import JobStage


def job_settings_for(database_url: str, redis_url: str) -> JobSettings:
    """Settings with timings short enough for a test to wait for them."""
    return JobSettings(
        database_url=SecretStr(database_url),
        redis_url=SecretStr(redis_url),
        job_lease_seconds=30,
        job_heartbeat_seconds=1,
        job_max_attempts=3,
        job_retry_base_seconds=1,
        job_retry_max_seconds=1,
    )


@pytest.fixture
def job_settings(migrated_database_url: str, redis_server_url: str) -> JobSettings:
    return job_settings_for(migrated_database_url, redis_server_url)


@pytest.fixture
async def sessions(job_settings: JobSettings) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_database_engine(job_settings)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def stream_prefix() -> str:
    """A prefix for stream names no other test uses, so that tests share one Redis safely."""
    return f"test-jobs-{uuid.uuid4().hex}"


@pytest.fixture
def stream(stream_prefix: str) -> str:
    """The stream the dispatcher sends this test's no-op jobs to."""
    return job_stream(JobStage.NOOP, stream_prefix)


@pytest.fixture
async def redis(job_settings: JobSettings) -> AsyncIterator[Redis]:
    """A plain Redis client, for looking at a stream from outside the broker."""
    client = Redis.from_url(job_settings.redis_url.get_secret_value())
    yield client
    await client.aclose()
