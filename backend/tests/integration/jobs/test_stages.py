"""WI-015 C5, C7 and C10: jobs for a video, a lease held while work writes its result, and work per stage (on a stream per stage since WI-017)."""

import asyncio
import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.core.settings import JobSettings
from n2watch.jobs.broker import create_publisher, job_stream, publish_job
from n2watch.jobs.service import (
    Lease,
    LeaseLost,
    claim_job,
    complete_job,
    enqueue_job,
    hold_lease,
    reclaim_expired_leases,
)
from n2watch.jobs.tables import JobStage, JobStatus, OutboxEvent, ProcessingJob
from n2watch.jobs.worker import StageWorker, run_job, serve_stages
from tests.integration.conftest import add_discovered_video
from tests.integration.jobs.harness import age_lease, enqueue_noop_job, load_job, wait_for_status

Sessions = async_sessionmaker[AsyncSession]


async def _add_video(sessions: Sessions, youtube_video_id: str = "AAAAAAAAAAA") -> uuid.UUID:
    async with sessions.begin() as session:
        return await add_discovered_video(await session.connection(), youtube_video_id)


async def _enqueue_processing(sessions: Sessions, video_id: uuid.UUID) -> uuid.UUID | None:
    async with sessions.begin() as session:
        return await enqueue_job(
            session, JobStage.PROCESS_VIDEO, f"process_video:{video_id}", video_id=video_id
        )


async def _count(sessions: Sessions, table: type[ProcessingJob] | type[OutboxEvent]) -> int:
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(table)) or 0


async def test_c5_a_processing_job_names_its_video(sessions: Sessions) -> None:
    video_id = await _add_video(sessions)

    job_id = await _enqueue_processing(sessions, video_id)

    assert job_id is not None
    job = await load_job(sessions, job_id)
    assert (job.stage, job.video_id, job.status) == (
        JobStage.PROCESS_VIDEO,
        video_id,
        JobStatus.QUEUED,
    )


async def test_c5_a_video_gets_no_second_processing_job_while_one_is_active_or_after_success(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    video_id = await _add_video(sessions)
    job_id = await _enqueue_processing(sessions, video_id)
    assert job_id is not None
    while_queued = await _enqueue_processing(sessions, video_id)
    async with sessions.begin() as session:
        lease = await claim_job(session, job_id, job_settings)
        assert lease is not None
        await complete_job(session, lease)

    after_success = await _enqueue_processing(sessions, video_id)

    assert (while_queued, after_success) == (None, None)
    assert await _count(sessions, ProcessingJob) == 1
    assert await _count(sessions, OutboxEvent) == 1


async def test_c5_a_video_whose_processing_job_failed_can_be_queued_again(
    sessions: Sessions,
) -> None:
    video_id = await _add_video(sessions)
    job_id = await _enqueue_processing(sessions, video_id)
    assert job_id is not None
    async with sessions.begin() as session:
        failed = await session.get_one(ProcessingJob, job_id)
        failed.status = JobStatus.FAILED

    again = await _enqueue_processing(sessions, video_id)

    assert again is not None
    assert await _count(sessions, ProcessingJob) == 2


async def test_c5_other_videos_and_other_stages_are_not_held_back(sessions: Sessions) -> None:
    first = await _add_video(sessions, "AAAAAAAAAAA")
    second = await _add_video(sessions, "BBBBBBBBBBB")

    assert await _enqueue_processing(sessions, first) is not None
    assert await _enqueue_processing(sessions, second) is not None
    assert await enqueue_noop_job(sessions)


async def test_c7_hold_lease_passes_while_the_lease_is_held(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    async with sessions.begin() as session:
        lease = await claim_job(session, job_id, job_settings)
    assert lease is not None

    async with sessions.begin() as session:
        await hold_lease(session, lease)


async def test_c7_hold_lease_refuses_a_worker_whose_job_was_reclaimed(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    job_id = await enqueue_noop_job(sessions)
    async with sessions.begin() as session:
        lease = await claim_job(session, job_id, job_settings)
    assert lease is not None
    await age_lease(sessions, job_id)
    async with sessions.begin() as session:
        assert await reclaim_expired_leases(session, job_settings) == 1

    with pytest.raises(LeaseLost):
        async with sessions.begin() as session:
            await hold_lease(session, lease)


async def _serve_briefly(
    sessions: Sessions,
    settings: JobSettings,
    stream_prefix: str,
    stages: list[StageWorker],
    until_job: uuid.UUID,
    status: JobStatus,
) -> None:
    """Run a worker with these stages until the job has `status`, dispatching meanwhile."""
    stop = asyncio.Event()
    worker = asyncio.create_task(serve_stages(settings, sessions, stages, stop, stream_prefix))
    try:
        await wait_for_status(sessions, until_job, status, dispatch=(settings, stream_prefix))
    finally:
        stop.set()
        await asyncio.wait_for(worker, 20)


async def test_c10_a_job_runs_with_the_work_of_its_stage(
    sessions: Sessions, job_settings: JobSettings, stream_prefix: str
) -> None:
    ran: list[str] = []

    async def noop_work(lease: Lease) -> None:
        ran.append("noop")

    async def discovery_work(lease: Lease) -> None:
        ran.append("discovery")

    job_id = await enqueue_noop_job(sessions)

    await _serve_briefly(
        sessions,
        job_settings,
        stream_prefix,
        [StageWorker(JobStage.NOOP, noop_work), StageWorker(JobStage.DISCOVERY, discovery_work)],
        job_id,
        JobStatus.SUCCEEDED,
    )

    assert ran == ["noop"]


async def test_c10_a_job_of_a_stage_the_worker_has_no_work_for_is_left_queued_and_unclaimed(
    sessions: Sessions, job_settings: JobSettings, stream_prefix: str
) -> None:
    """Since WI-017 each stage has its own stream: a worker never receives another stage's job."""
    video_id = await _add_video(sessions)
    job_id = await _enqueue_processing(sessions, video_id)
    assert job_id is not None
    noop_id = await enqueue_noop_job(sessions)

    async def must_not_run(lease: Lease) -> None:
        if lease.job_id == job_id:
            raise AssertionError("a process_video job ran as a no-op")

    # Once the no-op job, published in the same pass, has run, so would the other have.
    await _serve_briefly(
        sessions,
        job_settings,
        stream_prefix,
        [StageWorker(JobStage.NOOP, must_not_run)],
        noop_id,
        JobStatus.SUCCEEDED,
    )

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts, job.fencing_token) == (JobStatus.QUEUED, 0, 0)


async def test_c10_a_message_on_the_wrong_stream_leaves_the_job_untouched(
    sessions: Sessions, job_settings: JobSettings, stream_prefix: str
) -> None:
    """The claim names the worker's stage: a stray message cannot mark a job done with the wrong work."""
    video_id = await _add_video(sessions)
    job_id = await _enqueue_processing(sessions, video_id)
    assert job_id is not None
    publisher = create_publisher(job_settings)
    try:
        await publish_job(publisher, job_id, job_stream(JobStage.NOOP, stream_prefix))
    finally:
        await publisher.shutdown()
    noop_id = await enqueue_noop_job(sessions)
    ran: list[uuid.UUID] = []

    async def record(lease: Lease) -> None:
        ran.append(lease.job_id)

    # One job at a time, in stream order: once the no-op job has run, the stray message has been handled.
    await _serve_briefly(
        sessions,
        job_settings,
        stream_prefix,
        [StageWorker(JobStage.NOOP, record, concurrent_jobs=1)],
        noop_id,
        JobStatus.SUCCEEDED,
    )

    assert ran == [noop_id]
    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts, job.fencing_token) == (JobStatus.QUEUED, 0, 0)


async def test_c10_a_message_for_an_unknown_job_runs_nothing(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    async def must_not_run(lease: Lease) -> None:
        raise AssertionError("an unknown job ran")

    await run_job(sessions, job_settings, uuid.uuid4(), must_not_run)
