"""A video discovery finds again gets its summary job back, within a bound (WI-017 review; FR-08 row 3).

A summary job fails for good after a long enough model outage. The video
keeps its transcript; the next check that finds the video queues the summary
again, up to `MAX_FAILED_SUMMARY_JOBS` failed jobs.
"""

import uuid

import pytest
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.jobs.tables import JobStage, JobStatus, ProcessingJob
from nt2w.pipeline.rediscovery import MAX_FAILED_SUMMARY_JOBS, queue_what_is_missing
from nt2w.pipeline.transcription_stage import queue_summary
from nt2w.videos.transcripts import Transcript, store_transcript
from tests.integration.conftest import add_discovered_video
from tests.integration.pipeline.test_summary_stage import NO_SPEECH, RAIN

Sessions = async_sessionmaker[AsyncSession]


async def transcribed_video(
    sessions: Sessions, failed_summary_jobs: int = 0, transcript: Transcript = RAIN
) -> uuid.UUID:
    async with sessions.begin() as session:
        video_id = await add_discovered_video(await session.connection(), "CCCCCCCCCCC")
        await store_transcript(session, video_id, transcript)
        for _ in range(failed_summary_jobs):
            await session.execute(
                insert(ProcessingJob).values(
                    job_key=f"summarise_video:{video_id}",
                    stage=JobStage.SUMMARISE_VIDEO,
                    status=JobStatus.FAILED,
                    video_id=video_id,
                )
            )
    return video_id


async def found_again(sessions: Sessions, video_id: uuid.UUID) -> list[str]:
    """Run the step as discovery does; return the statuses of the video's summary jobs."""
    async with sessions.begin() as session:
        await queue_what_is_missing(session, video_id)
    async with sessions() as session:
        return sorted(
            await session.scalars(
                select(ProcessingJob.status).where(
                    ProcessingJob.video_id == video_id,
                    ProcessingJob.stage == JobStage.SUMMARISE_VIDEO,
                )
            )
        )


@pytest.mark.parametrize("failed", [1, MAX_FAILED_SUMMARY_JOBS - 1])
async def test_a_transcribed_video_whose_summary_failed_gets_a_new_summary_job(
    sessions: Sessions, failed: int
) -> None:
    video_id = await transcribed_video(sessions, failed_summary_jobs=failed)

    assert await found_again(sessions, video_id) == [JobStatus.FAILED] * failed + [JobStatus.QUEUED]


async def test_after_the_bound_only_an_explicit_reprocessing_tries_again(
    sessions: Sessions,
) -> None:
    video_id = await transcribed_video(sessions, failed_summary_jobs=MAX_FAILED_SUMMARY_JOBS)

    assert await found_again(sessions, video_id) == [JobStatus.FAILED] * MAX_FAILED_SUMMARY_JOBS


async def test_a_summary_job_already_waiting_is_not_queued_twice(sessions: Sessions) -> None:
    video_id = await transcribed_video(sessions)
    async with sessions.begin() as session:
        await queue_summary(session, video_id)

    assert await found_again(sessions, video_id) == [JobStatus.QUEUED]


async def test_a_video_without_a_transcript_gets_no_summary_job(sessions: Sessions) -> None:
    async with sessions.begin() as session:
        video_id = await add_discovered_video(await session.connection(), "DDDDDDDDDDD")

    assert await found_again(sessions, video_id) == []


async def test_wi017_a_video_with_no_speech_gets_no_summary_job(sessions: Sessions) -> None:
    video_id = await transcribed_video(sessions, transcript=NO_SPEECH)

    assert await found_again(sessions, video_id) == []
