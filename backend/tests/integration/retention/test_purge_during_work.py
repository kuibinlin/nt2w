"""WI-029 C4, C5: work running for a channel when it is purged saves nothing and brings no row back.

Each job runs through the worker's own `run_job`, with its real stage code
and a fake at YouTube's or the model's edge that holds its answer until the
purge has committed.
"""

import asyncio
import uuid
from datetime import UTC, datetime
from functools import partial
from zoneinfo import ZoneInfo

from sqlalchemy import select, text

from nt2w.accounts.tables import User, UserRole
from nt2w.channels import service as channels
from nt2w.channels.links import ChannelPage
from nt2w.channels.sync_job import run_sync
from nt2w.channels.tables import Channel, SyncRun
from nt2w.channels.youtube import FoundChannel
from nt2w.core.settings import JobSettings
from nt2w.discovery.sources import Upload, UploadList
from nt2w.discovery.windows import Publication
from nt2w.jobs.service import enqueue_job
from nt2w.jobs.tables import JobStage, ProcessingJob
from nt2w.jobs.worker import run_job
from nt2w.pipeline.summary_stage import summary_work
from nt2w.pipeline.transcription_stage import transcription_work
from nt2w.retention import service as retention
from nt2w.videos.transcripts import store_transcript
from tests.integration.pipeline.fakes import ScriptedChatModel
from tests.integration.pipeline.test_transcription_stage import ONE_SEGMENT, must_not_download
from tests.integration.retention.support import (
    UNFOLLOWED_CHANNEL,
    Sessions,
    add_account,
    count,
    rows_of,
    seed_channel,
    wait_for_lock_waits,
)
from tests.unit.asr.fakes import FakeSpeechModels, models_once

SINGAPORE = ZoneInfo("Asia/Singapore")
WAIT_SECONDS = 20


async def purge(sessions: Sessions, administrator: User, channel_id: uuid.UUID) -> None:
    async with sessions() as session:
        await retention.purge_channel(session, administrator, channel_id)


async def test_c4_a_summary_whose_model_answers_after_the_purge_is_not_saved(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    administrator = await add_account(sessions, "admin", UserRole.ADMIN)
    channel = await seed_channel(sessions, UNFOLLOWED_CHANNEL, administrator.id)
    processed = channel.video_ids[0]
    async with sessions.begin() as session:
        # A second summary, as a new summary configuration would ask for.
        job_id = await enqueue_job(
            session,
            JobStage.SUMMARISE_VIDEO,
            f"summarise_video:again:{processed}",
            video_id=processed,
        )
    assert job_id is not None
    hold = asyncio.Event()
    model = ScriptedChatModel(reply="A summary written too late.", hold=hold)

    working = asyncio.create_task(
        run_job(sessions, job_settings, job_id, summary_work(sessions, model))
    )
    await asyncio.wait_for(model.writing.wait(), WAIT_SECONDS)
    await purge(sessions, administrator, channel.id)
    hold.set()
    await asyncio.wait_for(working, WAIT_SECONDS)

    assert all(rows == 0 for rows in (await rows_of(sessions, channel)).values())
    assert (
        await count(sessions, "SELECT count(*) FROM processing_jobs WHERE id = :id", id=job_id) == 0
    )
    assert await count(sessions, "SELECT count(*) FROM summaries") == 0


class HeldSource:
    """YouTube's list of a channel's uploads, answered only once `answer` is set."""

    def __init__(self, uploads: list[Upload]) -> None:
        self.uploads = uploads
        self.asked = asyncio.Event()
        self.answer = asyncio.Event()

    async def uploads_since(self, youtube_channel_id: str, since: datetime) -> UploadList:
        self.asked.set()
        await self.answer.wait()
        return UploadList(list(self.uploads), complete=True)


class NoYouTube:
    async def resolve(self, page: ChannelPage) -> FoundChannel:
        raise AssertionError("YouTube was asked")


async def test_c4_a_discovery_whose_answer_comes_after_the_purge_saves_no_video_and_no_channel(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    administrator = await add_account(sessions, "admin", UserRole.ADMIN)
    user = await add_account(sessions, "user")
    async with sessions() as session:
        subscription = await channels.follow_channel(
            session,
            NoYouTube(),
            user.id,
            UNFOLLOWED_CHANNEL,
            SINGAPORE,
            channel_limit=10,
            follows_per_hour=10,
        )
    async with sessions() as session:
        job_id = await session.scalar(
            select(SyncRun.job_id).where(SyncRun.subscription_id == subscription.id)
        )
    assert job_id is not None
    found = Upload("newUpload01", "A new upload", Publication.exact(datetime.now(UTC)))
    source = HeldSource([found])

    working = asyncio.create_task(
        run_job(sessions, job_settings, job_id, partial(run_sync, sessions, job_settings, [source]))
    )
    await asyncio.wait_for(source.asked.wait(), WAIT_SECONDS)
    # The user leaves while YouTube is asked, and the administrator purges at once.
    async with sessions() as session:
        await channels.remove_subscription(session, user.id, subscription.id)
    await purge(sessions, administrator, subscription.channel_id)
    source.answer.set()
    await asyncio.wait_for(working, WAIT_SECONDS)

    async with sessions() as session:
        assert await session.scalar(select(Channel.id)) is None
    assert await count(sessions, "SELECT count(*) FROM videos") == 0
    assert await count(sessions, "SELECT count(*) FROM processing_jobs") == 0


async def test_c5_jobs_a_worker_makes_while_the_purge_waits_for_it_are_purged_too(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    administrator = await add_account(sessions, "admin", UserRole.ADMIN)
    channel = await seed_channel(sessions, UNFOLLOWED_CHANNEL, administrator.id)
    queued = channel.video_ids[1]
    async with sessions.begin() as session:
        # Its transcript is complete, so its processing job's save only queues a summary job.
        await store_transcript(session, queued, ONE_SEGMENT)
        job_id = await session.scalar(
            select(ProcessingJob.id).where(
                ProcessingJob.video_id == queued, ProcessingJob.stage == JobStage.PROCESS_VIDEO
            )
        )
    assert job_id is not None
    models, _ = models_once(FakeSpeechModels([]))
    work = transcription_work(sessions, job_settings, models, must_not_download)

    async with sessions() as blocker, blocker.begin():
        # The worker saves the new summary job while holding its own job, and
        # stops at the new job's outbox event, uncommitted.
        await blocker.execute(text("LOCK TABLE outbox_events IN ACCESS EXCLUSIVE MODE"))
        working = asyncio.create_task(run_job(sessions, job_settings, job_id, work))
        await wait_for_lock_waits(sessions, 1)
        # The purge waits for the worker's job.
        purging = asyncio.create_task(purge(sessions, administrator, channel.id))
        await wait_for_lock_waits(sessions, 2)
    await asyncio.wait_for(purging, WAIT_SECONDS)
    await asyncio.wait_for(working, WAIT_SECONDS)

    assert all(rows == 0 for rows in (await rows_of(sessions, channel)).values())
    assert await count(sessions, "SELECT count(*) FROM processing_jobs") == 0
    assert await count(sessions, "SELECT count(*) FROM outbox_events") == 0


async def test_c4_a_message_for_a_purged_job_is_dropped(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    administrator = await add_account(sessions, "admin", UserRole.ADMIN)
    channel = await seed_channel(sessions, UNFOLLOWED_CHANNEL, administrator.id)
    model = ScriptedChatModel()
    await purge(sessions, administrator, channel.id)

    for job_id in channel.job_ids:
        await run_job(sessions, job_settings, job_id, summary_work(sessions, model))

    assert model.calls == 0
    assert all(rows == 0 for rows in (await rows_of(sessions, channel)).values())
