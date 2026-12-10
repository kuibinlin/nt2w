"""WI-019 C11: the scheduler process ticks until it is stopped, survives a failing tick, and marks itself alive.

WI-026 C5 and C12: each tick that runs records the scheduler's heartbeat, and
the health check runs at its own interval without holding up the ticks.
"""

import asyncio
from contextlib import AbstractAsyncContextManager
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w import scheduler_main
from nt2w.core.settings import JobSettings
from nt2w.operations.heartbeats import SCHEDULER
from nt2w.operations.tables import Heartbeat
from nt2w.scheduler_main import run_scheduler
from nt2w.scheduling.tick import SCHEDULER_LOCK_KEY
from tests.integration.scheduling.support import (
    Sessions,
    add_channel,
    add_subscription,
    add_user,
    database_now,
    runs_of,
    set_schedule,
)


async def no_health_check() -> None:
    pass


class StopAfterFirstTick:
    """The test's sessions, which ask the scheduler to stop as its first tick begins."""

    def __init__(self, sessions: Sessions, stop: asyncio.Event) -> None:
        self.sessions = sessions
        self.stop = stop
        self.ticks = 0

    def begin(self) -> AbstractAsyncContextManager[AsyncSession]:
        self.ticks += 1
        self.stop.set()
        return self.sessions.begin()


async def test_c11_the_scheduler_ticks_and_stops_when_asked(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    user_id = await add_user(sessions, "first")
    channel_id = await add_channel(sessions, "UCschedulerchannel00000a")
    now = await database_now(sessions)
    await add_subscription(sessions, user_id, channel_id, now - timedelta(hours=3))
    await set_schedule(sessions, user_id, now - timedelta(minutes=1))
    stop = asyncio.Event()
    stopping: Any = StopAfterFirstTick(sessions, stop)

    await asyncio.wait_for(run_scheduler(stopping, job_settings, stop, no_health_check), timeout=10)

    assert stopping.ticks == 1
    assert len(await runs_of(sessions, user_id)) == 1


class FailOnceThenStop:
    """The test's sessions: the first tick finds the database away; the second works and stops."""

    def __init__(self, sessions: Sessions, stop: asyncio.Event) -> None:
        self.sessions = sessions
        self.stop = stop
        self.ticks = 0

    def begin(self) -> AbstractAsyncContextManager[AsyncSession]:
        self.ticks += 1
        if self.ticks == 1:
            raise ConnectionError("database away")
        self.stop.set()
        return self.sessions.begin()


async def test_c11_after_a_failing_tick_the_next_one_runs_and_only_a_good_tick_marks_it_alive(
    sessions: Sessions, job_settings: JobSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id = await add_user(sessions, "first")
    channel_id = await add_channel(sessions, "UCschedulerchannel00000a")
    now = await database_now(sessions)
    await add_subscription(sessions, user_id, channel_id, now - timedelta(hours=3))
    await set_schedule(sessions, user_id, now - timedelta(minutes=1))
    alive_after_tick: list[int] = []
    stop = asyncio.Event()
    flaky: Any = FailOnceThenStop(sessions, stop)
    monkeypatch.setattr(scheduler_main, "mark_alive", lambda: alive_after_tick.append(flaky.ticks))
    # No wait between ticks: below the setting's minimum of five seconds, which `model_copy` does not check.
    no_wait = job_settings.model_copy(update={"scheduler_tick_seconds": 0})

    await asyncio.wait_for(run_scheduler(flaky, no_wait, stop, no_health_check), timeout=10)

    assert flaky.ticks == 2
    assert len(await runs_of(sessions, user_id)) == 1
    assert alive_after_tick and set(alive_after_tick) == {2}  # never after the failed tick


class StopAfterTicks:
    """The test's sessions, which ask the scheduler to stop as tick number `ticks` begins."""

    def __init__(self, sessions: Sessions, stop: asyncio.Event, ticks: int) -> None:
        self.sessions = sessions
        self.stop = stop
        self.ticks_to_run = ticks
        self.ticks = 0

    def begin(self) -> AbstractAsyncContextManager[AsyncSession]:
        self.ticks += 1
        if self.ticks == self.ticks_to_run:
            self.stop.set()
        return self.sessions.begin()


async def _scheduler_heartbeat(sessions: Sessions) -> object:
    async with sessions() as session:
        return await session.scalar(select(Heartbeat.beat_at).where(Heartbeat.service == SCHEDULER))


async def test_wi026_c5_a_tick_records_the_schedulers_heartbeat(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    assert await _scheduler_heartbeat(sessions) is None
    stop = asyncio.Event()
    stopping: Any = StopAfterTicks(sessions, stop, 1)

    await asyncio.wait_for(run_scheduler(stopping, job_settings, stop, no_health_check), timeout=10)

    assert await _scheduler_heartbeat(sessions) is not None


async def test_wi026_c5_an_idle_scheduler_whose_tick_found_the_lock_held_records_no_heartbeat(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    """The scheduler holding the lock beats for both; if it is stuck holding it, the heartbeat goes stale."""
    stop = asyncio.Event()
    stopping: Any = StopAfterTicks(sessions, stop, 1)
    async with sessions.begin() as other_scheduler:
        await other_scheduler.execute(select(func.pg_advisory_xact_lock(SCHEDULER_LOCK_KEY)))

        await asyncio.wait_for(
            run_scheduler(stopping, job_settings, stop, no_health_check), timeout=10
        )

    assert await _scheduler_heartbeat(sessions) is None


async def test_wi026_c12_a_failing_health_check_does_not_stop_the_ticks(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    attempts: list[int] = []
    stop = asyncio.Event()
    stopping: Any = StopAfterTicks(sessions, stop, 3)

    async def failing_health_check() -> None:
        attempts.append(stopping.ticks)
        raise ConnectionError("the database went away during the check")

    no_wait = job_settings.model_copy(
        update={"scheduler_tick_seconds": 0, "alert_check_seconds": 0}
    )

    await asyncio.wait_for(run_scheduler(stopping, no_wait, stop, failing_health_check), timeout=10)

    assert stopping.ticks == 3
    assert attempts[:2] == [1, 2]  # after each tick; the stop may cancel the last


async def test_wi026_c12_a_slow_health_check_holds_up_neither_the_ticks_nor_the_sign_of_life(
    sessions: Sessions, job_settings: JobSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sends to platforms that do not answer can take minutes; ticks go on, and no second check starts."""
    started: list[int] = []
    cancelled = asyncio.Event()
    alive_after_tick: list[int] = []
    stop = asyncio.Event()
    stopping: Any = StopAfterTicks(sessions, stop, 4)
    monkeypatch.setattr(
        scheduler_main, "mark_alive", lambda: alive_after_tick.append(stopping.ticks)
    )

    async def never_ending_health_check() -> None:
        started.append(stopping.ticks)
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    no_wait = job_settings.model_copy(
        update={"scheduler_tick_seconds": 0, "alert_check_seconds": 0}
    )

    await asyncio.wait_for(
        run_scheduler(stopping, no_wait, stop, never_ending_health_check), timeout=10
    )

    assert stopping.ticks == 4
    assert set(alive_after_tick) >= {1, 2, 3}
    assert started == [1]
    assert cancelled.is_set()  # the stop cancels it rather than waiting on it


async def test_wi026_c12_the_health_check_runs_at_its_own_interval(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    checks: list[int] = []
    stop = asyncio.Event()
    stopping: Any = StopAfterTicks(sessions, stop, 4)

    async def health_check() -> None:
        checks.append(stopping.ticks)

    ticks_without_wait = job_settings.model_copy(update={"scheduler_tick_seconds": 0})

    await asyncio.wait_for(
        run_scheduler(stopping, ticks_without_wait, stop, health_check), timeout=10
    )

    assert stopping.ticks == 4
    assert checks == [1]  # the next is due alert_check_seconds later
