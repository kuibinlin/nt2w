"""The scheduler process: one tick every `N2WATCH_SCHEDULER_TICK_SECONDS` (FR-05, ADR-0015).

Run as `python -m n2watch.scheduler_main` (compose service `scheduler`).
`scheduling/tick.py` is the tick; this module only repeats it until the
process is told to stop. Two schedulers may run: the tick's advisory lock
makes the second one idle.
"""

import asyncio
from contextlib import suppress

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import n2watch.all_tables  # noqa: F401 -- the whole schema, so that every foreign key resolves
from n2watch.core.database import create_database_engine
from n2watch.core.logging import configure_logging
from n2watch.core.settings import Settings, load_settings
from n2watch.jobs.lifecycle import ALIVE_EVERY_SECONDS, mark_alive, stop_on_signals
from n2watch.scheduling.tick import run_tick

logger = structlog.stdlib.get_logger(__name__)


async def run_scheduler(
    sessions: async_sessionmaker[AsyncSession], settings: Settings, stop: asyncio.Event
) -> None:
    """Tick until `stop` is set. A failed tick is logged and the next one tries again.

    Between ticks the process keeps showing it is alive, as long as its last
    tick succeeded: a tick is rarer than the health check's patience.
    """
    loop = asyncio.get_running_loop()
    next_tick_at = loop.time()
    last_tick_succeeded = False
    while not stop.is_set():
        if loop.time() >= next_tick_at:
            next_tick_at = loop.time() + settings.scheduler_tick_seconds
            tick_began_at = loop.time()
            try:
                async with sessions.begin() as session:
                    due_schedules = await run_tick(session, settings)
                last_tick_succeeded = True
                _log_tick(due_schedules, loop.time() - tick_began_at, settings)
            except Exception:  # the isolation point: PostgreSQL is away; next tick
                logger.exception("scheduler tick failed")
                last_tick_succeeded = False
        if last_tick_succeeded:
            mark_alive()
        with suppress(TimeoutError):
            await asyncio.wait_for(
                stop.wait(), min(ALIVE_EVERY_SECONDS, max(0.0, next_tick_at - loop.time()))
            )


def _log_tick(due_schedules: int | None, duration_seconds: float, settings: Settings) -> None:
    """Log a tick that did something, and warn of one that took longer than the interval (ADR-0015)."""
    if duration_seconds > settings.scheduler_tick_seconds:
        logger.warning(
            "scheduler tick took longer than its interval",
            due_schedules=due_schedules,
            duration_seconds=round(duration_seconds, 3),
        )
    elif due_schedules:
        logger.info(
            "scheduler tick",
            due_schedules=due_schedules,
            duration_seconds=round(duration_seconds, 3),
        )


async def _serve(settings: Settings) -> None:
    engine = create_database_engine(settings)
    stop = stop_on_signals()
    logger.info("scheduler started")
    try:
        await run_scheduler(async_sessionmaker(engine, expire_on_commit=False), settings, stop)
    finally:
        await engine.dispose()
        logger.info("scheduler stopped")


def main() -> None:
    settings = load_settings()
    configure_logging(settings)
    asyncio.run(_serve(settings))


if __name__ == "__main__":
    main()
