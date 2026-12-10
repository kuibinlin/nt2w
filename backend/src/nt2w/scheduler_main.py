"""The scheduler process: a tick every `NT2W_SCHEDULER_TICK_SECONDS` (FR-05, ADR-0015), and the health check.

Run as `python -m nt2w.scheduler_main` (compose service `scheduler`). The tick
is `scheduling/tick.py`; each tick that runs also records the scheduler's
heartbeat. Every `NT2W_ALERT_CHECK_SECONDS` the process starts the health
check, which raises and sends alerts (`operations/alerts.py`, ADR-0021). It
runs beside the ticks, not between them, because its sends may wait on slow
platforms. This module only repeats both until the process is told to stop.
A second scheduler is harmless: the advisory locks of the tick and of the
health check keep it idle.
"""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from functools import partial

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import nt2w.all_tables  # noqa: F401 -- the whole schema, so that every foreign key resolves
from nt2w.core.database import create_database_engine
from nt2w.core.logging import configure_logging
from nt2w.core.settings import Settings, load_settings
from nt2w.jobs.lifecycle import ALIVE_EVERY_SECONDS, mark_alive, stop_on_signals
from nt2w.notifications.credentials import CredentialCipher
from nt2w.notifications.sending import platform_client
from nt2w.operations.alerts import check_alerts
from nt2w.operations.heartbeats import SCHEDULER, record_heartbeat
from nt2w.scheduling.tick import run_tick

logger = structlog.stdlib.get_logger(__name__)


async def run_scheduler(
    sessions: async_sessionmaker[AsyncSession],
    settings: Settings,
    stop: asyncio.Event,
    health_check: Callable[[], Awaitable[None]],
) -> None:
    """Tick, and run the health check, each at its own interval, until `stop` is set.

    A failed tick or health check is logged and the next one tries again. The
    health check runs as a task of its own, one at a time, so that a slow one
    holds up neither the ticks nor the sign of life; one still running when
    the process stops is cancelled. Between ticks the process keeps marking
    itself alive, as long as its last tick succeeded, because ticks can be
    further apart than the container health check waits.
    """
    loop = asyncio.get_running_loop()
    next_tick_at = loop.time()
    # The first health check follows the first tick, which records the heartbeat it reads.
    next_health_check_at = loop.time()
    running_check: asyncio.Task[None] | None = None
    last_tick_succeeded = False
    while not stop.is_set():
        if loop.time() >= next_tick_at:
            next_tick_at = loop.time() + settings.scheduler_tick_seconds
            tick_began_at = loop.time()
            try:
                async with sessions.begin() as session:
                    due_schedules = await run_tick(session, settings)
                    # Only the scheduler that holds the tick's lock beats: one
                    # stuck while holding it must show as stale.
                    if due_schedules is not None:
                        await record_heartbeat(session, SCHEDULER)
                last_tick_succeeded = True
                _log_tick(due_schedules, loop.time() - tick_began_at, settings)
            except Exception:  # isolation point: e.g. PostgreSQL is away; the next tick retries
                logger.exception("scheduler tick failed")
                last_tick_succeeded = False
        if last_tick_succeeded:
            mark_alive()
        is_checking = running_check is not None and not running_check.done()
        if not stop.is_set() and not is_checking and loop.time() >= next_health_check_at:
            next_health_check_at = loop.time() + settings.alert_check_seconds
            running_check = asyncio.create_task(_run_health_check(health_check))
            is_checking = True
        next_due_at = next_tick_at if is_checking else min(next_tick_at, next_health_check_at)
        with suppress(TimeoutError):
            await asyncio.wait_for(
                stop.wait(), min(ALIVE_EVERY_SECONDS, max(0.0, next_due_at - loop.time()))
            )
    if running_check is not None:
        running_check.cancel()
        with suppress(asyncio.CancelledError):
            await running_check


async def _run_health_check(health_check: Callable[[], Awaitable[None]]) -> None:
    try:
        await health_check()
    except Exception:  # the isolation point: a failing check must not stop the ticks
        logger.exception("health check failed")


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
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    # Alerts go to administrators' destinations, whose credentials need the key.
    cipher = CredentialCipher(settings.notification_key) if settings.notification_key else None
    if cipher is None:
        logger.warning("NT2W_NOTIFICATION_KEY is not set: alerts are raised but not sent")
    stop = stop_on_signals()
    logger.info("scheduler started")
    try:
        async with platform_client(settings.notification_timeout_seconds) as client:
            health_check = partial(check_alerts, sessions, settings, cipher, client)
            await run_scheduler(sessions, settings, stop, health_check)
    finally:
        await engine.dispose()
        logger.info("scheduler stopped")


def main() -> None:
    settings = load_settings()
    configure_logging(settings)
    asyncio.run(_serve(settings))


if __name__ == "__main__":
    main()
