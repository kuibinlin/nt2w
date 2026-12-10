"""WI-015 AC-06 and C5: discovered uploads become one canonical video each and one processing job each."""

import asyncio
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.channels.tables import Channel
from nt2w.discovery.saving import MAX_FAILED_PROCESSING_JOBS, save_uploads
from nt2w.discovery.sources import Upload
from nt2w.discovery.windows import Publication
from nt2w.jobs.tables import JobStage, JobStatus, OutboxEvent, ProcessingJob
from nt2w.videos.tables import PublicationPrecision, Video

Sessions = async_sessionmaker[AsyncSession]

EXACT = Publication.exact(datetime(2026, 12, 6, 9, 30, tzinfo=UTC))


def upload(
    video_id: str,
    publication: Publication = EXACT,
    *,
    title: str | None = "A video",
    duration_seconds: int | None = 600,
) -> Upload:
    return Upload(video_id, title, publication, duration_seconds=duration_seconds)


async def add_channel(sessions: Sessions) -> uuid.UUID:
    async with sessions.begin() as session:
        channel_id: uuid.UUID | None = await session.scalar(
            insert(Channel)
            .values(id=uuid.uuid4(), youtube_channel_id="UCtestchannel0000000000a")
            .returning(Channel.id)
        )
    assert channel_id is not None
    return channel_id


async def save(sessions: Sessions, channel_id: uuid.UUID, uploads: list[Upload]) -> int:
    async with sessions.begin() as session:
        return await save_uploads(session, channel_id, uploads)


async def videos(sessions: Sessions) -> list[Video]:
    async with sessions() as session:
        return list(await session.scalars(select(Video).order_by(Video.youtube_video_id)))


async def processing_jobs(sessions: Sessions) -> list[ProcessingJob]:
    async with sessions() as session:
        return list(
            await session.scalars(
                select(ProcessingJob).where(ProcessingJob.stage == JobStage.PROCESS_VIDEO)
            )
        )


async def test_c5_a_new_upload_becomes_a_video_and_one_queued_processing_job(
    sessions: Sessions,
) -> None:
    channel_id = await add_channel(sessions)

    queued = await save(sessions, channel_id, [upload("AAAAAAAAAAA", title="Q&A <b>")])

    [video] = await videos(sessions)
    assert (video.channel_id, video.youtube_video_id, video.title) == (
        channel_id,
        "AAAAAAAAAAA",
        "Q&A <b>",
    )
    assert video.youtube_url == "https://www.youtube.com/watch?v=AAAAAAAAAAA"
    assert (video.published_at, video.publication_date, video.publication_precision) == (
        datetime(2026, 12, 6, 9, 30, tzinfo=UTC),
        date(2026, 12, 6),
        PublicationPrecision.EXACT,
    )
    assert video.duration_seconds == 600
    [job] = await processing_jobs(sessions)
    assert queued == 1
    assert (job.video_id, job.status, job.job_key) == (
        video.id,
        JobStatus.QUEUED,
        f"process_video:{video.id}",
    )
    async with sessions() as session:
        assert await session.get(OutboxEvent, job.id) is not None


async def test_ac06_two_simultaneous_runs_finding_the_same_videos_make_one_row_and_one_job_each(
    sessions: Sessions,
) -> None:
    channel_id = await add_channel(sessions)
    found = [upload("AAAAAAAAAAA"), upload("BBBBBBBBBBB"), upload("CCCCCCCCCCC")]
    both_inside = asyncio.Barrier(2)

    async def run(uploads: list[Upload]) -> int:
        async with sessions.begin() as session:
            # Both transactions are open before either saves, so neither sees the other's rows.
            await session.scalar(select(func.now()))
            await both_inside.wait()
            return await save_uploads(session, channel_id, uploads)

    queued = await asyncio.gather(run(found), run(list(reversed(found))))

    assert sum(queued) == 3
    assert [video.youtube_video_id for video in await videos(sessions)] == [
        "AAAAAAAAAAA",
        "BBBBBBBBBBB",
        "CCCCCCCCCCC",
    ]
    jobs = await processing_jobs(sessions)
    assert len(jobs) == 3
    assert len({job.video_id for job in jobs}) == 3


async def test_c5_a_rediscovered_video_is_not_queued_again_even_after_its_job_finished(
    sessions: Sessions,
) -> None:
    channel_id = await add_channel(sessions)
    await save(sessions, channel_id, [upload("AAAAAAAAAAA")])
    async with sessions.begin() as session:
        [job] = (await session.scalars(select(ProcessingJob))).all()
        job.status = JobStatus.SUCCEEDED

    queued = await save(sessions, channel_id, [upload("AAAAAAAAAAA", title="Renamed")])

    assert queued == 0
    assert len(await processing_jobs(sessions)) == 1
    [video] = await videos(sessions)
    assert video.title == "Renamed"  # metadata is refreshed


async def test_c5_a_rediscovered_video_whose_job_failed_is_queued_again(sessions: Sessions) -> None:
    channel_id = await add_channel(sessions)
    await save(sessions, channel_id, [upload("AAAAAAAAAAA")])
    async with sessions.begin() as session:
        [job] = (await session.scalars(select(ProcessingJob))).all()
        job.status = JobStatus.FAILED

    queued = await save(sessions, channel_id, [upload("AAAAAAAAAAA")])

    assert queued == 1
    statuses = sorted(job.status for job in await processing_jobs(sessions))
    assert statuses == sorted([JobStatus.FAILED, JobStatus.QUEUED])


async def test_wi019_a_video_whose_processing_keeps_failing_is_not_queued_again_by_later_checks(
    sessions: Sessions,
) -> None:
    channel_id = await add_channel(sessions)
    for _ in range(MAX_FAILED_PROCESSING_JOBS):
        assert await save(sessions, channel_id, [upload("AAAAAAAAAAA")]) == 1
        async with sessions.begin() as session:
            await session.execute(
                update(ProcessingJob)
                .where(ProcessingJob.status == JobStatus.QUEUED)
                .values(status=JobStatus.FAILED)
            )

    queued = await save(sessions, channel_id, [upload("AAAAAAAAAAA")])

    assert queued == 0
    assert len(await processing_jobs(sessions)) == MAX_FAILED_PROCESSING_JOBS


async def test_c5_a_date_only_answer_never_replaces_an_exact_time_but_an_exact_one_replaces_a_date(
    sessions: Sessions,
) -> None:
    channel_id = await add_channel(sessions)
    date_only = Publication.date_only(date(2026, 12, 6))
    await save(
        sessions, channel_id, [upload("AAAAAAAAAAA", EXACT), upload("BBBBBBBBBBB", date_only)]
    )

    await save(
        sessions,
        channel_id,
        [
            upload("AAAAAAAAAAA", date_only, title=None, duration_seconds=None),
            upload("BBBBBBBBBBB", EXACT),
        ],
    )

    first, second = await videos(sessions)
    assert (first.publication_precision, first.published_at) == (
        PublicationPrecision.EXACT,
        EXACT.published_at,
    )
    # A title or length the second answer lacks keeps the stored one.
    assert (first.title, first.duration_seconds) == ("A video", 600)
    assert (second.publication_precision, second.published_at) == (
        PublicationPrecision.EXACT,
        EXACT.published_at,
    )


async def test_c5_a_date_only_video_is_stored_without_a_made_up_time(sessions: Sessions) -> None:
    channel_id = await add_channel(sessions)

    await save(
        sessions, channel_id, [upload("AAAAAAAAAAA", Publication.date_only(date(2026, 12, 5)))]
    )

    [video] = await videos(sessions)
    assert (video.published_at, video.publication_date, video.publication_precision) == (
        None,
        date(2026, 12, 5),
        PublicationPrecision.DATE,
    )
