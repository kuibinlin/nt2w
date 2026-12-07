"""The worker: receives job messages from Redis through Taskiq and runs each job under a lease.

Run as `python -m n2watch.worker_main` (compose service `worker`), which says
what work each job stage does. For each message it looks up the job's stage,
claims the job in PostgreSQL, does the work while a heartbeat keeps
the lease, and commits the outcome only while the lease is still its own.
Taskiq acknowledges the message after that commit, so a worker that dies
before it leaves the message pending. A message for a job that is finished,
running elsewhere or not yet due is acknowledged and dropped: the job's row,
not the message, says when it must run again, and the dispatcher sends a new
message then. So is a message for a job of a stage this worker has no work
for: the job stays queued, unclaimed, and its message is sent again later.
"""

import asyncio
import uuid
from collections.abc import Callable, Coroutine, Mapping
from contextlib import suppress
from typing import Any

import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from taskiq import AsyncBroker
from taskiq.acks import AcknowledgeType
from taskiq.receiver import Receiver
from taskiq_redis import RedisStreamBroker

from n2watch.core.database import create_database_engine
from n2watch.core.logging import configure_logging
from n2watch.core.settings import JobSettings, load_job_settings
from n2watch.jobs.broker import RUN_JOB_TASK, create_broker
from n2watch.jobs.lifecycle import ALIVE_EVERY_SECONDS, mark_alive, stop_on_signals
from n2watch.jobs.service import (
    Lease,
    LeaseLost,
    claim_job,
    complete_job,
    extend_lease,
    fail_job,
)
from n2watch.jobs.tables import ProcessingJob

Work = Callable[[Lease], Coroutine[Any, Any, None]]
"""What a job does. Blocking work must run in a thread (`asyncio.to_thread`),
so that it cannot stop the heartbeat, which runs on the event loop (spec §19.9).

When the lease is lost the work is cancelled, which stops it at its next await.
A thread is not stopped by that: it runs on, and fencing keeps its writes out.
Stages that block for long need a cooperative stop of their own."""

WorkByStage = Mapping[str, Work]
"""The work of each job stage a worker runs."""

MakeWork = Callable[[async_sessionmaker[AsyncSession], JobSettings], WorkByStage]
"""Builds a worker process's work for each stage, from its database sessions and settings."""

# Jobs one worker process runs at the same time. A no-op job needs no tuning;
# the pipeline stages get a setting each (spec §17.3).
MAX_CONCURRENT_JOBS = 10

# Wait before reconnecting after Redis went away, so a long outage is not a busy loop.
RECONNECT_DELAY_SECONDS = 1

logger = structlog.stdlib.get_logger(__name__)


async def do_nothing(lease: Lease) -> None:
    """The work of a no-op job (WI-008): none. The job is still claimed, leased and completed."""


async def run_job(
    sessions: async_sessionmaker[AsyncSession], settings: JobSettings, job_id: uuid.UUID, work: Work
) -> None:
    """Claim the job, do its work under a heartbeat, and save the outcome if the lease still holds."""
    log = logger.bind(job_id=str(job_id))
    async with sessions.begin() as session:
        lease = await claim_job(session, job_id, settings)
    if lease is None:
        log.info("job not claimed: finished, running elsewhere, not yet due or unknown")
        return
    log = log.bind(attempt=lease.attempt)

    working = asyncio.create_task(work(lease))
    beating = asyncio.create_task(_keep_lease(sessions, settings, lease))
    try:
        await asyncio.wait({working, beating}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        # The heartbeat ends only when the lease is lost, and then the work must stop too.
        beating.cancel()
        working.cancel()
        await asyncio.gather(working, beating, return_exceptions=True)

    if working.cancelled():
        heartbeat_error = None if beating.cancelled() else beating.exception()
        if heartbeat_error is not None:
            log.error(
                "heartbeat crashed; work stopped, lease left to expire", exc_info=heartbeat_error
            )
        else:
            log.warning("job lost to another worker; its work was stopped and nothing saved")
        return
    error = working.exception()
    try:
        async with sessions.begin() as session:
            if error is None:
                await complete_job(session, lease)
            else:
                await fail_job(session, lease, error, settings)
    except LeaseLost:
        log.warning("job lost to another worker before its outcome was saved; outcome discarded")
        return
    if error is None:
        log.info("job succeeded")
    else:
        log.warning("job attempt failed", error_type=type(error).__name__, exc_info=error)


async def _keep_lease(
    sessions: async_sessionmaker[AsyncSession], settings: JobSettings, lease: Lease
) -> None:
    """Extend the lease at every heartbeat; return only once it is lost."""
    while True:
        await asyncio.sleep(settings.job_heartbeat_seconds)
        try:
            async with sessions.begin() as session:
                still_held = await extend_lease(session, lease, settings)
        except (OSError, SQLAlchemyError) as error:
            # A missed beat is not a lost lease. Try again at the next one; if
            # the lease expires meanwhile, fencing keeps this worker's writes out.
            logger.warning(
                "heartbeat failed", job_id=str(lease.job_id), error_type=type(error).__name__
            )
            continue
        if not still_held:
            return


async def run_job_of_its_stage(
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    job_id: uuid.UUID,
    work_by_stage: WorkByStage,
) -> None:
    """Run the job with its stage's work; leave it untouched if this worker has none for the stage."""
    async with sessions() as session:
        stage = await session.scalar(select(ProcessingJob.stage).where(ProcessingJob.id == job_id))
    work = work_by_stage.get(stage) if stage is not None else None
    if work is None:
        logger.info("job left for a worker that runs its stage", job_id=str(job_id), stage=stage)
        return
    await run_job(sessions, settings, job_id, work)


def register_job_task(
    broker: AsyncBroker,
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    work_by_stage: WorkByStage,
) -> None:
    """Give the broker the task that every job message names."""

    async def run_job_message(job_id: str) -> None:
        await run_job_of_its_stage(sessions, settings, uuid.UUID(job_id), work_by_stage)

    broker.register_task(run_job_message, task_name=RUN_JOB_TASK)


async def receive_jobs(broker: AsyncBroker, stop: asyncio.Event) -> None:
    """Run jobs from the stream until `stop` is set.

    When Redis goes away, or comes back without its data and so without the
    consumer group, Taskiq's receiver fails. Start it again after a short wait:
    its start-up declares the consumer group anew. Any other failure is retried
    the same way, with its traceback in the log.
    """
    broker.is_worker_process = True
    while not stop.is_set():
        receiver = Receiver(
            broker,
            max_async_tasks=MAX_CONCURRENT_JOBS,
            # Acknowledge once the task has returned, that is after run_job
            # committed the outcome (there is no result backend to wait for).
            ack_type=AcknowledgeType.WHEN_SAVED,
            run_startup=True,
        )
        try:
            await receiver.listen(stop)
        except Exception:  # the isolation point: log, then start the receiver again
            logger.exception("receiving jobs failed; starting again")
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), RECONNECT_DELAY_SECONDS)


async def _report_alive(broker: RedisStreamBroker, stop: asyncio.Event) -> None:
    """Touch the liveness file while Redis answers, for Docker's health check."""
    while not stop.is_set():
        try:
            async with Redis(connection_pool=broker.connection_pool) as redis:
                await redis.ping()
            mark_alive()
        except RedisError:
            pass  # not alive: the file grows old and the health check says so
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), ALIVE_EVERY_SECONDS)


async def _serve(settings: JobSettings, make_work: MakeWork) -> None:
    engine = create_database_engine(settings)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    broker = create_broker(settings)
    register_job_task(broker, sessions, settings, make_work(sessions, settings))
    stop = stop_on_signals()
    logger.info("worker started")
    try:
        await asyncio.gather(receive_jobs(broker, stop), _report_alive(broker, stop))
    finally:
        await broker.shutdown()
        await engine.dispose()
        logger.info("worker stopped")


def main(make_work: MakeWork) -> None:
    """Run a worker process until SIGTERM, with the work `make_work` gives for each stage."""
    settings = load_job_settings()
    configure_logging(settings)
    asyncio.run(_serve(settings, make_work))
