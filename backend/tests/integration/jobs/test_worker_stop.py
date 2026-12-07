"""AC-31 (WI-014): a worker that receives SIGTERM during a job gives the job back without using an attempt.

The worker runs in a child process and gets a real SIGTERM, as from `docker stop`,
while its job blocks a thread, as inference does.
"""

import signal
import subprocess
import sys
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.core.settings import JobSettings
from n2watch.jobs.broker import create_broker
from n2watch.jobs.dispatcher import dispatch_once
from n2watch.jobs.tables import JobStatus
from tests.integration.jobs.harness import (
    enqueue_noop_job,
    load_outbox_event,
    running_worker,
    wait_for_status,
)

Sessions = async_sessionmaker[AsyncSession]

STOPPING_WORKER = Path(__file__).with_name("stopping_worker.py")
EXIT_TIMEOUT_SECONDS = 20


async def test_ac31_sigterm_during_a_job_returns_it_to_the_queue_and_another_worker_completes_it(
    sessions: Sessions, job_settings: JobSettings, stream: str, stream_prefix: str, tmp_path: Path
) -> None:
    job_id = await enqueue_noop_job(sessions)
    broker = create_broker(job_settings, stream_prefix)
    try:
        await dispatch_once(sessions, broker, job_settings, stream_prefix)
    finally:
        await broker.shutdown()

    with (tmp_path / "worker.log").open("wb") as log:
        child = subprocess.Popen(
            [
                sys.executable,
                str(STOPPING_WORKER),
                job_settings.database_url.get_secret_value(),
                job_settings.redis_url.get_secret_value(),
                stream,
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            await wait_for_status(sessions, job_id, JobStatus.RUNNING)
            child.send_signal(signal.SIGTERM)
            exit_code = child.wait(timeout=EXIT_TIMEOUT_SECONDS)
        finally:
            child.kill()
            child.wait()

    assert exit_code == 0, (tmp_path / "worker.log").read_text()
    released = await wait_for_status(sessions, job_id, JobStatus.QUEUED)
    assert (released.attempts, released.last_error) == (0, None)
    assert (await load_outbox_event(sessions, job_id)).published_at is None

    async with running_worker(job_settings, sessions, stream):
        done = await wait_for_status(
            sessions, job_id, JobStatus.SUCCEEDED, dispatch=(job_settings, stream_prefix)
        )
    assert (done.attempts, done.fencing_token) == (1, 2)
