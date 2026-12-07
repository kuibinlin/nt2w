"""WI-017 C5: each job stage has a stream of its own, and a worker reads only the streams of the stages it runs (spec §18.3)."""

import asyncio
import uuid

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.core.settings import JobSettings
from n2watch.jobs.broker import create_publisher, job_stream, publish_job
from n2watch.jobs.dispatcher import publish_due_events
from n2watch.jobs.service import Lease, enqueue_job
from n2watch.jobs.tables import JobStage, JobStatus
from n2watch.jobs.worker import SaveResult, StageWorker, do_nothing, serve_stages
from tests.integration.jobs.harness import (
    enqueue_noop_job,
    load_job,
    stream_length,
    wait_for_status,
    wait_until,
)

Sessions = async_sessionmaker[AsyncSession]


async def _enqueue(sessions: Sessions, stage: JobStage) -> uuid.UUID:
    async with sessions.begin() as session:
        job_id = await enqueue_job(session, stage, f"{stage}:{uuid.uuid4()}")
    assert job_id is not None
    return job_id


async def test_c5_the_dispatcher_sends_each_job_to_the_stream_of_its_stage(
    sessions: Sessions, job_settings: JobSettings, stream_prefix: str, redis: Redis
) -> None:
    await enqueue_noop_job(sessions)
    await _enqueue(sessions, JobStage.PROCESS_VIDEO)
    await _enqueue(sessions, JobStage.PROCESS_VIDEO)

    publisher = create_publisher(job_settings)
    try:
        assert await publish_due_events(sessions, publisher, stream_prefix) == 3
    finally:
        await publisher.shutdown()

    assert await stream_length(redis, job_stream(JobStage.NOOP, stream_prefix)) == 1
    assert await stream_length(redis, job_stream(JobStage.PROCESS_VIDEO, stream_prefix)) == 2
    assert await stream_length(redis, job_stream(JobStage.SUMMARISE_VIDEO, stream_prefix)) == 0


class HeldWork:
    """Work that counts the jobs it is running at once, and runs until the test lets it end."""

    def __init__(self) -> None:
        self.running = 0
        self.most_at_once = 0
        self.may_finish = asyncio.Event()

    async def __call__(self, lease: Lease) -> SaveResult | None:
        self.running += 1
        self.most_at_once = max(self.most_at_once, self.running)
        try:
            await self.may_finish.wait()
        finally:
            self.running -= 1
        return None


async def test_c5_a_worker_runs_only_its_stages_and_each_within_its_own_limit(
    sessions: Sessions, job_settings: JobSettings, stream_prefix: str
) -> None:
    transcriptions = [await _enqueue(sessions, JobStage.PROCESS_VIDEO) for _ in range(3)]
    noop = await enqueue_noop_job(sessions)
    summary = await _enqueue(sessions, JobStage.SUMMARISE_VIDEO)
    held = HeldWork()
    stop = asyncio.Event()
    worker = asyncio.create_task(
        serve_stages(
            job_settings,
            sessions,
            [
                StageWorker(JobStage.PROCESS_VIDEO, held, concurrent_jobs=1),
                StageWorker(JobStage.NOOP, do_nothing),
            ],
            stop,
            stream_prefix,
        )
    )
    try:
        # The no-op job runs at once although every transcription slot is taken.
        await wait_for_status(
            sessions, noop, JobStatus.SUCCEEDED, dispatch=(job_settings, stream_prefix)
        )

        async def one_transcription_running() -> bool:
            statuses = [(await load_job(sessions, job_id)).status for job_id in transcriptions]
            return statuses.count(JobStatus.RUNNING) == 1

        await wait_until(one_transcription_running)
        # A limit that holds is the absence of an event, which no condition can
        # wait for: give a second job the time it would need to start.
        await asyncio.sleep(0.5)
        held.may_finish.set()
        for job_id in transcriptions:
            await wait_for_status(
                sessions, job_id, JobStatus.SUCCEEDED, dispatch=(job_settings, stream_prefix)
            )
    finally:
        stop.set()
        await asyncio.wait_for(worker, 20)

    assert held.most_at_once == 1
    # No stage of this worker reads the summary's stream, so its job is still waiting.
    assert (await load_job(sessions, summary)).status == JobStatus.QUEUED


async def test_c5_a_stream_nobody_reads_keeps_about_its_maximum_and_drops_the_oldest(
    job_settings: JobSettings, stream_prefix: str, redis: Redis
) -> None:
    """Messages for a stage without a worker are sent again and again; the stream stays bounded."""
    settings = job_settings.model_copy(update={"job_stream_max_messages": 1000})
    stream = job_stream(JobStage.PROCESS_VIDEO, stream_prefix)
    publisher = create_publisher(settings)
    try:
        for _ in range(3000):
            await publish_job(publisher, uuid.uuid4(), stream)
    finally:
        await publisher.shutdown()

    # MAXLEN ~ keeps at least the maximum, and drops only whole blocks of entries.
    assert 1000 <= await stream_length(redis, stream) < 1500
