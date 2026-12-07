"""WI-019 C11: the scheduler process ticks until it is stopped, survives a failing tick, and marks itself alive."""

import asyncio
from contextlib import AbstractAsyncContextManager
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch import scheduler_main
from n2watch.core.settings import JobSettings
from n2watch.scheduler_main import run_scheduler
from tests.integration.scheduling.support import (
    Sessions,
    add_channel,
    add_subscription,
    add_user,
    database_now,
    runs_of,
    set_schedule,
)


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

    await asyncio.wait_for(run_scheduler(stopping, job_settings, stop), timeout=10)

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
    # No wait between ticks; the setting's own minimum is a few seconds.
    no_wait = job_settings.model_copy(update={"scheduler_tick_seconds": 0})

    await asyncio.wait_for(run_scheduler(flaky, no_wait, stop), timeout=10)

    assert flaky.ticks == 2
    assert len(await runs_of(sessions, user_id)) == 1
    assert alive_after_tick and set(alive_after_tick) == {2}  # never after the failed tick
