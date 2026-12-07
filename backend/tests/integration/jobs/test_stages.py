"""WI-015 C5, C7 and C10: jobs for a video, a lease held while work writes its result, and work per stage."""

import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.core.settings import JobSettings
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
from n2watch.jobs.worker import run_job_of_its_stage
from tests.integration.conftest import add_discovered_video
from tests.integration.jobs.harness import age_lease, enqueue_noop_job, load_job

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


async def test_c10_a_job_runs_with_the_work_of_its_stage(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    ran: list[str] = []

    async def noop_work(lease: Lease) -> None:
        ran.append("noop")

    async def discovery_work(lease: Lease) -> None:
        ran.append("discovery")

    job_id = await enqueue_noop_job(sessions)

    await run_job_of_its_stage(
        sessions,
        job_settings,
        job_id,
        {JobStage.NOOP: noop_work, JobStage.DISCOVERY: discovery_work},
    )

    assert ran == ["noop"]
    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED


async def test_c10_a_job_of_a_stage_the_worker_has_no_work_for_is_left_queued_and_unclaimed(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    video_id = await _add_video(sessions)
    job_id = await _enqueue_processing(sessions, video_id)
    assert job_id is not None

    async def must_not_run(lease: Lease) -> None:
        raise AssertionError("a process_video job ran as a no-op")

    await run_job_of_its_stage(sessions, job_settings, job_id, {JobStage.NOOP: must_not_run})

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts, job.fencing_token) == (JobStatus.QUEUED, 0, 0)


async def test_c10_a_message_for_an_unknown_job_runs_nothing(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    async def must_not_run(lease: Lease) -> None:
        raise AssertionError("an unknown job ran")

    await run_job_of_its_stage(sessions, job_settings, uuid.uuid4(), {JobStage.NOOP: must_not_run})
