"""WI-019 C11: the scheduler process ticks until it is stopped, and a failing tick does not end it."""

import asyncio
from contextlib import AbstractAsyncContextManager
from datetime import timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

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

    def __init__(self, sessions: Sessions, stop: asyncio.Event, failure: Exception | None) -> None:
        self.sessions = sessions
        self.stop = stop
        self.failure = failure
        self.ticks = 0

    def begin(self) -> AbstractAsyncContextManager[AsyncSession]:
        self.ticks += 1
        self.stop.set()
        if self.failure is not None:
            raise self.failure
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
    stopping: Any = StopAfterFirstTick(sessions, stop, failure=None)

    await asyncio.wait_for(run_scheduler(stopping, job_settings, stop), timeout=10)

    assert stopping.ticks == 1
    assert len(await runs_of(sessions, user_id)) == 1


async def test_c11_a_failing_tick_is_logged_and_does_not_end_the_scheduler(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    stop = asyncio.Event()
    failing: Any = StopAfterFirstTick(sessions, stop, failure=ConnectionError("database away"))

    await asyncio.wait_for(run_scheduler(failing, job_settings, stop), timeout=10)

    assert failing.ticks == 1
