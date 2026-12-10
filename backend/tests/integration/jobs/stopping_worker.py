"""A worker for the SIGTERM test: it runs a job whose work blocks a thread until it is told to stop.

The test runs it as a child process and sends it SIGTERM, as `docker stop` does.
The work stands in for inference: a thread that cannot be cancelled, only asked
to stop.

Usage: python stopping_worker.py DATABASE_URL REDIS_URL STREAM
"""

import asyncio
import sys
import threading

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from nt2w.core.database import create_database_engine
from nt2w.core.settings import JobSettings
from nt2w.jobs.broker import create_broker
from nt2w.jobs.lifecycle import stop_on_signals
from nt2w.jobs.service import Lease
from nt2w.jobs.tables import JobStage
from nt2w.jobs.worker import SaveResult, StageWorker, work_until_stopped


async def block_a_thread_until_stopped(lease: Lease) -> SaveResult | None:
    told_to_stop = threading.Event()
    # Cancelling the awaiting task does not stop the thread; setting the event does.
    try:
        await asyncio.to_thread(told_to_stop.wait)
    finally:
        told_to_stop.set()
    return None


async def main(database_url: str, redis_url: str, stream: str) -> None:
    settings = JobSettings(
        database_url=SecretStr(database_url),
        redis_url=SecretStr(redis_url),
        job_heartbeat_seconds=1,
    )
    engine = create_database_engine(settings)
    broker = create_broker(settings, stream)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        await work_until_stopped(
            broker,
            sessions,
            settings,
            StageWorker(JobStage.NOOP, block_a_thread_until_stopped),
            stop_on_signals(),
        )
    finally:
        await broker.shutdown()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
