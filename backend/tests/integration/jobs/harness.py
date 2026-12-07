"""What the queue tests do again and again: run a worker, wait for a job, and age its timestamps.

The lease and the outbox use PostgreSQL's clock. Instead of waiting for a lease
to expire, a test moves the expiry into the past.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import timedelta

from redis.asyncio import Redis
from redis.exceptions import ResponseError
from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.core.settings import JobSettings
from n2watch.jobs.broker import CONSUMER_GROUP, create_broker, create_publisher
from n2watch.jobs.dispatcher import dispatch_once
from n2watch.jobs.service import enqueue_job
from n2watch.jobs.tables import JobStage, OutboxEvent, ProcessingJob
from n2watch.jobs.worker import StageWorker, Work, do_nothing, receive_jobs, register_job_task

Sessions = async_sessionmaker[AsyncSession]

WAIT_TIMEOUT_SECONDS = 20
POLL_SECONDS = 0.05
LONG_AGO = timedelta(days=1)


async def enqueue_noop_job(sessions: Sessions, job_key: str | None = None) -> uuid.UUID:
    async with sessions.begin() as session:
        job_id = await enqueue_job(session, JobStage.NOOP, job_key or f"noop:{uuid.uuid4()}")
    assert job_id is not None
    return job_id


async def load_job(sessions: Sessions, job_id: uuid.UUID) -> ProcessingJob:
    async with sessions() as session:
        job = await session.get_one(ProcessingJob, job_id)
        return job


async def load_outbox_event(sessions: Sessions, job_id: uuid.UUID) -> OutboxEvent:
    async with sessions() as session:
        event = await session.get_one(OutboxEvent, job_id)
        return event


async def wait_for_status(
    sessions: Sessions,
    job_id: uuid.UUID,
    status: str,
    *,
    dispatch: tuple[JobSettings, str] | None = None,
) -> ProcessingJob:
    """Wait until the job has `status`, running a dispatcher pass on each try when asked.

    `dispatch` is the settings and the stream prefix the dispatcher publishes under.
    """

    async def has_status() -> bool:
        if dispatch is not None:
            settings, stream_prefix = dispatch
            broker = create_publisher(settings)
            try:
                await dispatch_once(sessions, broker, settings, stream_prefix)
            finally:
                await broker.shutdown()
        return (await load_job(sessions, job_id)).status == status

    await wait_until(has_status)
    return await load_job(sessions, job_id)


async def wait_until(condition: Callable[[], Awaitable[bool]]) -> None:
    async with asyncio.timeout(WAIT_TIMEOUT_SECONDS):
        while not await condition():
            await asyncio.sleep(POLL_SECONDS)


async def age_lease(sessions: Sessions, job_id: uuid.UUID) -> None:
    """Make the job's lease look expired, as if its worker had stopped beating long ago."""
    async with sessions.begin() as session:
        await session.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id)
            .values(lease_expires_at=func.now() - LONG_AGO)
        )


async def age_publication(sessions: Sessions, job_id: uuid.UUID) -> None:
    """Make the job's message look published long ago and never answered."""
    async with sessions.begin() as session:
        await session.execute(
            update(OutboxEvent)
            .where(OutboxEvent.job_id == job_id)
            .values(published_at=func.now() - LONG_AGO)
        )


async def make_due(sessions: Sessions, job_id: uuid.UUID) -> None:
    """Skip the job's retry delay."""
    async with sessions.begin() as session:
        await session.execute(
            update(ProcessingJob).where(ProcessingJob.id == job_id).values(available_at=func.now())
        )
        await session.execute(
            update(OutboxEvent).where(OutboxEvent.job_id == job_id).values(available_at=func.now())
        )


async def pending_message_count(redis: Redis, stream: str) -> int:
    """Messages delivered to a worker of the group and not yet acknowledged."""
    try:
        summary = await redis.xpending(stream, CONSUMER_GROUP)
    except ResponseError:  # no such stream or group yet: nothing is pending
        return 0
    count: int = summary["pending"]
    return count


async def stream_length(redis: Redis, stream: str) -> int:
    length: int = await redis.xlen(stream)
    return length


@asynccontextmanager
async def running_worker(
    settings: JobSettings, sessions: Sessions, stream: str, work: Work = do_nothing
) -> AsyncIterator[None]:
    """Run a worker in this process, with its own consumer name, until the block ends."""
    broker = create_broker(settings, stream)
    jobs = register_job_task(broker, sessions, settings, StageWorker(JobStage.NOOP, work))
    stop = asyncio.Event()
    receiving = asyncio.create_task(receive_jobs(broker, stop, jobs))
    try:
        yield
    finally:
        stop.set()
        await asyncio.wait_for(receiving, WAIT_TIMEOUT_SECONDS)
        await broker.shutdown()
