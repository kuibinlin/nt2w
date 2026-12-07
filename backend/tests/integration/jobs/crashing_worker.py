"""A worker for the crash tests: it stops at a chosen moment and waits there to be killed.

The tests run it as a child process and end it with SIGKILL, so that, as in a
real crash, no `finally` block, Taskiq clean-up or acknowledgement runs.

Usage: python crashing_worker.py DATABASE_URL REDIS_URL STREAM MOMENT, where MOMENT is
  during-work  the job is claimed and its work never ends (a crash before commit);
  before-ack   the job's outcome is committed and its message never acknowledged
               (a crash after commit).
"""

import asyncio
import sys
from typing import Any

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker
from taskiq import TaskiqMessage, TaskiqMiddleware, TaskiqResult

from n2watch.core.database import create_database_engine
from n2watch.core.settings import JobSettings
from n2watch.jobs.broker import create_broker
from n2watch.jobs.service import Lease
from n2watch.jobs.tables import JobStage
from n2watch.jobs.worker import StageWorker, Work, do_nothing, receive_jobs, register_job_task


class WaitForeverBeforeAcknowledging(TaskiqMiddleware):
    """Taskiq calls this after the task returned and before it acknowledges the message."""

    async def post_execute(self, message: TaskiqMessage, result: TaskiqResult[Any]) -> None:
        await asyncio.Event().wait()


async def wait_forever(lease: Lease) -> None:
    await asyncio.Event().wait()


async def main(database_url: str, redis_url: str, stream: str, moment: str) -> None:
    settings = JobSettings(
        database_url=SecretStr(database_url),
        redis_url=SecretStr(redis_url),
        job_heartbeat_seconds=1,
    )
    engine = create_database_engine(settings)
    broker = create_broker(settings, stream)
    work: Work = do_nothing
    if moment == "during-work":
        work = wait_forever
    elif moment == "before-ack":
        broker.add_middlewares(WaitForeverBeforeAcknowledging())
    else:
        raise SystemExit(f"unknown moment: {moment}")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    jobs = register_job_task(broker, sessions, settings, StageWorker(JobStage.NOOP, work))
    await receive_jobs(broker, asyncio.Event(), jobs)


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
