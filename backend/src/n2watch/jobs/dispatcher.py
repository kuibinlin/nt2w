"""The dispatcher: publishes job messages from the outbox, and repairs what crashes and Redis losses leave.

Run as `python -m n2watch.jobs.dispatcher` (compose service `dispatcher`).
Once a second it
1. reclaims jobs whose worker stopped beating (the lease expired), which
   schedules their next attempt;
2. re-arms the outbox events of jobs still waiting long after their message
   was published, in case Redis lost it;
3. publishes every due outbox event to the stream of its job's stage.

Each step is its own short transaction. Rows are locked with SKIP LOCKED, so
two dispatchers can run at once without sending the same event twice in one pass.
"""

import asyncio
from contextlib import suppress

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from taskiq import AsyncBroker
from taskiq.exceptions import SendTaskError

from n2watch.core.database import create_database_engine
from n2watch.core.logging import configure_logging
from n2watch.core.settings import JobSettings, load_job_settings
from n2watch.jobs.broker import (
    JOB_STREAM_PREFIX,
    create_publisher,
    job_stream,
    publish_job,
)
from n2watch.jobs.lifecycle import mark_alive, stop_on_signals
from n2watch.jobs.service import rearm_unanswered_events, reclaim_expired_leases
from n2watch.jobs.tables import OutboxEvent, ProcessingJob

PASS_INTERVAL_SECONDS = 1
PUBLISH_BATCH_SIZE = 100

logger = structlog.stdlib.get_logger(__name__)


async def dispatch_once(
    sessions: async_sessionmaker[AsyncSession],
    broker: AsyncBroker,
    settings: JobSettings,
    stream_prefix: str = JOB_STREAM_PREFIX,
) -> None:
    """One pass: reclaim expired leases, re-arm unanswered events, publish what is due."""
    async with sessions.begin() as session:
        reclaimed = await reclaim_expired_leases(session, settings)
    async with sessions.begin() as session:
        rearmed = await rearm_unanswered_events(session, settings)
    published = await publish_due_events(sessions, broker, stream_prefix)
    if reclaimed or rearmed or published:
        logger.info("dispatch pass", reclaimed=reclaimed, rearmed=rearmed, published=published)


async def publish_due_events(
    sessions: async_sessionmaker[AsyncSession],
    broker: AsyncBroker,
    stream_prefix: str = JOB_STREAM_PREFIX,
) -> int:
    """Publish due outbox events, marking each published only once Redis has taken it.

    If Redis fails part-way, the events already sent are marked and the rest
    stay for the next pass. A crash between publishing and committing sends a
    message twice, which the claim makes harmless. Returns how many were published.
    """
    published = 0
    async with sessions.begin() as session:
        due_events = await session.execute(
            select(OutboxEvent, ProcessingJob.stage)
            .join(ProcessingJob, ProcessingJob.id == OutboxEvent.job_id)
            .where(OutboxEvent.published_at.is_(None), OutboxEvent.available_at <= func.now())
            .order_by(OutboxEvent.available_at)
            .limit(PUBLISH_BATCH_SIZE)
            .with_for_update(of=OutboxEvent, skip_locked=True)
        )
        for event, stage in due_events:
            try:
                await publish_job(broker, event.job_id, job_stream(stage, stream_prefix))
            except SendTaskError as error:
                logger.warning(
                    "Redis did not take a job message; the rest wait for the next pass",
                    job_id=str(event.job_id),
                    error_type=type(error).__name__,
                )
                break
            event.published_at = func.now()
            published += 1
    return published


async def run_dispatcher(
    sessions: async_sessionmaker[AsyncSession],
    broker: AsyncBroker,
    settings: JobSettings,
    stop: asyncio.Event,
) -> None:
    """Dispatch once a second until `stop` is set. A failed pass is logged and tried again."""
    while not stop.is_set():
        try:
            await dispatch_once(sessions, broker, settings)
            mark_alive()
        except Exception:  # the isolation point: PostgreSQL or Redis is away; next pass
            logger.exception("dispatch pass failed")
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), PASS_INTERVAL_SECONDS)


async def _serve(settings: JobSettings) -> None:
    engine = create_database_engine(settings)
    # The dispatcher only publishes, to each job's own stream; it reads none.
    broker = create_publisher(settings)
    stop = stop_on_signals()
    logger.info("dispatcher started")
    try:
        await run_dispatcher(
            async_sessionmaker(engine, expire_on_commit=False), broker, settings, stop
        )
    finally:
        await broker.shutdown()
        await engine.dispose()
        logger.info("dispatcher stopped")


def main() -> None:
    settings = load_job_settings()
    configure_logging(settings)
    asyncio.run(_serve(settings))


if __name__ == "__main__":
    main()
