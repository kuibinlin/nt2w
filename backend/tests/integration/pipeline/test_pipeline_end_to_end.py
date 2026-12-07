"""A discovered video becomes a transcript, a summary and its deliveries through the real queue (WI-017 C7; AC-07, AC-08).

Everything between discovery and the deliveries is real: PostgreSQL, the
outbox, the dispatcher, Redis streams, a transcription worker and a general
worker, each serving only its own stages, and FFmpeg decoding the audio. Only
the outside world is faked: YouTube hands over a generated tone, the speech
models say scripted sentences, and the chat model replies with a fixed
summary. No delivery job runs, so nothing is sent.
"""

import asyncio
import shutil
import threading
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from n2watch.channels.tables import Channel
from n2watch.core.settings import JobSettings
from n2watch.discovery.saving import save_uploads
from n2watch.discovery.sources import Upload
from n2watch.discovery.windows import Publication
from n2watch.download.failures import DownloadFailed, FailureReason
from n2watch.download.youtube import Approve, ProgressCallback
from n2watch.jobs.broker import create_broker
from n2watch.jobs.dispatcher import dispatch_once
from n2watch.jobs.service import reclaim_expired_leases
from n2watch.jobs.tables import JobStage, JobStatus, ProcessingJob
from n2watch.jobs.worker import StageWorker, run_job, serve_stages
from n2watch.notifications.credentials import CredentialCipher
from n2watch.notifications.deliveries import enqueue_deliveries
from n2watch.notifications.platforms import Platform
from n2watch.notifications.tables import DeliveryStatus, NotificationDelivery
from n2watch.pipeline.summary_stage import summary_work
from n2watch.pipeline.transcription_stage import (
    queue_summary,
    transcription_work,
    youtube_audio,
)
from n2watch.summaries.chat_model import ChatModelUnavailable
from n2watch.summaries.tables import Summary
from n2watch.videos.transcripts import read_transcript
from tests.integration.jobs.harness import age_lease, wait_until
from tests.integration.notifications.support import add_destination, add_user, follow
from tests.integration.pipeline.fakes import ScriptedChatModel
from tests.integration.pipeline.test_transcription_stage import write_tone
from tests.unit.asr.fakes import FakeSpeechModels, models_once, said

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg is not installed")

Sessions = async_sessionmaker[AsyncSession]

YOUTUBE_ID = "BBBBBBBBBBB"
TITLE = "Rain in the hills"
CHANNEL_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")  # each test has its own database
CHANNEL_YOUTUBE_ID = "UChills00000000000000000"


class FakeYouTube:
    """Hands over a 25-second tone for every download, after failing as scripted."""

    def __init__(self, errors: list[Exception] | None = None) -> None:
        self.errors = errors or []
        self.downloads = 0

    def download(
        self,
        video_id: str,
        folder: Path,
        approve: Approve,
        on_progress: ProgressCallback | None = None,
    ) -> Path:
        self.downloads += 1
        if self.errors:
            raise self.errors.pop(0)
        return write_tone(folder / "downloaded.wav", rate=44_100)


def three_sentences(hold: threading.Event | None = None) -> FakeSpeechModels:
    return FakeSpeechModels([said("One."), said("Two."), said("Three.")], hold=hold)


@pytest.fixture
def settings(job_settings: JobSettings, tmp_path: Path) -> JobSettings:
    return job_settings.model_copy(
        update={"transcription_chunk_seconds": 10, "download_folder": tmp_path / "jobs"}
    )


async def add_channel(sessions: Sessions) -> None:
    async with sessions.begin() as session:
        await session.execute(
            insert(Channel)
            .values(id=CHANNEL_ID, youtube_channel_id=CHANNEL_YOUTUBE_ID, name="Hills")
            .on_conflict_do_nothing()
        )


async def discover_video(sessions: Sessions) -> uuid.UUID:
    """Save the upload as the discovery job does, which queues its `process_video` job; return the video."""
    await add_channel(sessions)
    async with sessions.begin() as session:
        upload = Upload(YOUTUBE_ID, TITLE, Publication.exact(datetime(2026, 12, 7, tzinfo=UTC)))
        # As `worker_main` gives it: a video found again gets the deliveries it lacks.
        await save_uploads(session, CHANNEL_ID, [upload], on_video_saved=enqueue_deliveries)
    job = await the_job(sessions, JobStage.PROCESS_VIDEO)  # one, however often it is found
    assert job.video_id is not None
    return job.video_id


async def add_follower_with_telegram(sessions: Sessions, username: str) -> uuid.UUID:
    """A user who follows the channel and has an enabled Telegram destination; return the destination."""
    await add_channel(sessions)
    user_id = await add_user(sessions, username)
    await follow(sessions, user_id, CHANNEL_ID)
    cipher = CredentialCipher(SecretStr(Fernet.generate_key().decode()))
    return await add_destination(sessions, cipher, user_id, Platform.TELEGRAM)


async def deliveries_of(sessions: Sessions, video_id: uuid.UUID) -> list[NotificationDelivery]:
    async with sessions() as session:
        return list(
            await session.scalars(
                select(NotificationDelivery).where(NotificationDelivery.video_id == video_id)
            )
        )


async def jobs_of(session: AsyncSession, stage: JobStage) -> list[ProcessingJob]:
    return list(await session.scalars(select(ProcessingJob).where(ProcessingJob.stage == stage)))


async def the_job(sessions: Sessions, stage: JobStage) -> ProcessingJob:
    async with sessions() as session:
        [job] = await jobs_of(session, stage)
    return job


async def stored_summaries(sessions: Sessions, video_id: uuid.UUID) -> list[str]:
    async with sessions() as session:
        return list(
            await session.scalars(select(Summary.summary_text).where(Summary.video_id == video_id))
        )


@asynccontextmanager
async def running(
    sessions: Sessions, settings: JobSettings, stream_prefix: str, stages: list[StageWorker]
) -> AsyncIterator[None]:
    """A worker process serving these stages, as `worker_main` runs one, until the block ends."""
    stop = asyncio.Event()
    worker = asyncio.create_task(serve_stages(settings, sessions, stages, stop, stream_prefix))
    try:
        yield
    finally:
        stop.set()
        await asyncio.wait_for(worker, 20)


async def dispatch_until_summarised(
    sessions: Sessions, settings: JobSettings, stream_prefix: str, video_id: uuid.UUID
) -> None:
    """Run dispatcher passes, as the dispatcher process does, until the video has its summary."""
    broker = create_broker(settings, stream_prefix)

    async def summarised() -> bool:
        await dispatch_once(sessions, broker, settings, stream_prefix)
        async with sessions() as session:
            [*summary_jobs] = await jobs_of(session, JobStage.SUMMARISE_VIDEO)
        return any(job.status == JobStatus.SUCCEEDED for job in summary_jobs)

    try:
        await wait_until(summarised)
    finally:
        await broker.shutdown()
    assert await stored_summaries(sessions, video_id) != []


def transcription_worker(
    sessions: Sessions, settings: JobSettings, youtube: FakeYouTube, models: FakeSpeechModels
) -> list[StageWorker]:
    """What `worker_main` gives the transcription role, with the outside world faked."""
    once, _ = models_once(models)
    work = transcription_work(sessions, settings, once, youtube_audio(settings, youtube))
    return [StageWorker(JobStage.PROCESS_VIDEO, work, concurrent_jobs=1)]


def general_worker(sessions: Sessions, chat_model: ScriptedChatModel) -> list[StageWorker]:
    """What `worker_main` gives the general role for summaries, with a fake chat model."""
    return [StageWorker(JobStage.SUMMARISE_VIDEO, summary_work(sessions, chat_model))]


async def test_c7_a_discovered_video_is_transcribed_and_summarised_once_through_the_queue(
    sessions: Sessions, settings: JobSettings, stream_prefix: str
) -> None:
    youtube = FakeYouTube()
    models = three_sentences()
    chat_model = ScriptedChatModel()
    telegram = await add_follower_with_telegram(sessions, "follower")
    video_id = await discover_video(sessions)

    async with (
        running(
            sessions,
            settings,
            stream_prefix,
            transcription_worker(sessions, settings, youtube, models),
        ),
        running(sessions, settings, stream_prefix, general_worker(sessions, chat_model)),
    ):
        await dispatch_until_summarised(sessions, settings, stream_prefix, video_id)

    transcription = await the_job(sessions, JobStage.PROCESS_VIDEO)
    summary = await the_job(sessions, JobStage.SUMMARISE_VIDEO)
    # The follower's delivery was queued with the summary, and waits for its job.
    [delivery] = await deliveries_of(sessions, video_id)
    delivery_job = await the_job(sessions, JobStage.DELIVERY)
    assert (delivery.destination_id, delivery.status, delivery.job_id) == (
        telegram,
        DeliveryStatus.PENDING,
        delivery_job.id,
    )
    assert delivery_job.status == JobStatus.QUEUED
    assert (transcription.status, transcription.attempts) == (JobStatus.SUCCEEDED, 1)
    assert (summary.status, summary.attempts, summary.video_id) == (
        JobStatus.SUCCEEDED,
        1,
        video_id,
    )
    async with sessions() as session:
        transcript = await read_transcript(session, video_id)
    assert transcript is not None
    assert [segment.text for segment in transcript.segments] == ["One.", "Two.", "Three."]
    assert await stored_summaries(sessions, video_id) == ["A summary of the video."]
    assert (youtube.downloads, chat_model.calls) == (1, 1)
    assert TITLE in chat_model.prompts[0][1].content
    # The audio is gone with the job's folder (FR-07).
    assert list(settings.download_folder.iterdir()) == []


async def test_ac07_repeating_any_stage_of_a_processed_video_does_no_work_again(
    sessions: Sessions, settings: JobSettings, stream_prefix: str
) -> None:
    """FR-08: what exists is reused, and only what is missing is made, down to each new follower's delivery."""
    youtube = FakeYouTube()
    models = three_sentences()
    chat_model = ScriptedChatModel()
    first = await add_follower_with_telegram(sessions, "first")
    video_id = await discover_video(sessions)
    async with (
        running(
            sessions,
            settings,
            stream_prefix,
            transcription_worker(sessions, settings, youtube, models),
        ),
        running(sessions, settings, stream_prefix, general_worker(sessions, chat_model)),
    ):
        await dispatch_until_summarised(sessions, settings, stream_prefix, video_id)
    transcription = await the_job(sessions, JobStage.PROCESS_VIDEO)
    first_summary = await the_job(sessions, JobStage.SUMMARISE_VIDEO)

    # Discovery finding the video again processes nothing again, and gives only
    # the follower who came since a delivery.
    second = await add_follower_with_telegram(sessions, "second")
    assert await discover_video(sessions) == video_id
    assert sorted(
        delivery.destination_id for delivery in await deliveries_of(sessions, video_id)
    ) == sorted([first, second])
    # A message delivered twice runs nothing.
    for job in (transcription, first_summary):
        await run_job(sessions, settings, job.id, must_not_run)
    # Asking for the summary again, through the queue, reuses the stored one,
    # and gives the newest follower their delivery.
    third = await add_follower_with_telegram(sessions, "third")
    async with sessions.begin() as session:
        await queue_summary(session, video_id)
    async with running(sessions, settings, stream_prefix, general_worker(sessions, chat_model)):
        broker = create_broker(settings, stream_prefix)
        try:

            async def all_summary_jobs_succeeded() -> bool:
                await dispatch_once(sessions, broker, settings, stream_prefix)
                async with sessions() as session:
                    summary_jobs = await jobs_of(session, JobStage.SUMMARISE_VIDEO)
                return len(summary_jobs) == 2 and all(
                    job.status == JobStatus.SUCCEEDED for job in summary_jobs
                )

            await wait_until(all_summary_jobs_succeeded)
        finally:
            await broker.shutdown()

    assert (youtube.downloads, len(models.recognised_seconds), chat_model.calls) == (1, 3, 1)
    assert await stored_summaries(sessions, video_id) == ["A summary of the video."]
    async with sessions() as session:
        assert len(await jobs_of(session, JobStage.PROCESS_VIDEO)) == 1
    deliveries = await deliveries_of(sessions, video_id)
    assert sorted(delivery.destination_id for delivery in deliveries) == sorted(
        [first, second, third]
    )


async def must_not_run(lease: object) -> None:
    raise AssertionError("a finished job ran again")


async def test_ac08_a_failing_download_and_a_failing_model_each_retry_only_their_own_stage(
    sessions: Sessions, settings: JobSettings, stream_prefix: str
) -> None:
    youtube = FakeYouTube(errors=[DownloadFailed(FailureReason.DOWNLOAD_FAILED, "timed out")])
    models = three_sentences()
    chat_model = ScriptedChatModel(errors=[ChatModelUnavailable("the model server did not answer")])
    video_id = await discover_video(sessions)

    async with (
        running(
            sessions,
            settings,
            stream_prefix,
            transcription_worker(sessions, settings, youtube, models),
        ),
        running(sessions, settings, stream_prefix, general_worker(sessions, chat_model)),
    ):
        await dispatch_until_summarised(sessions, settings, stream_prefix, video_id)

    transcription = await the_job(sessions, JobStage.PROCESS_VIDEO)
    summary = await the_job(sessions, JobStage.SUMMARISE_VIDEO)
    assert (transcription.status, transcription.attempts) == (JobStatus.SUCCEEDED, 2)
    assert (summary.status, summary.attempts) == (JobStatus.SUCCEEDED, 2)
    # The summary's retry did not transcribe again.
    assert (youtube.downloads, len(models.recognised_seconds), chat_model.calls) == (2, 3, 2)
    assert await stored_summaries(sessions, video_id) == ["A summary of the video."]


async def test_c7_a_transcription_job_whose_worker_stopped_beating_is_done_by_another_worker(
    sessions: Sessions, settings: JobSettings, stream_prefix: str
) -> None:
    """A worker that hangs or crashes mid-job stops beating; its lease expires and another worker does the job.

    The hung worker is not killed here (the queue's gate tests kill one with
    SIGKILL): its lease is aged, which is all the queue sees of a crash, the
    dispatcher's reclaim takes the job back, and the hung worker, stopped
    afterwards, can no longer save or give back anything.
    """
    hold = threading.Event()
    hung_models = three_sentences(hold=hold)
    models = three_sentences()
    chat_model = ScriptedChatModel()
    video_id = await discover_video(sessions)
    hung = transcription_worker(sessions, settings, FakeYouTube(), hung_models)
    replacement = transcription_worker(sessions, settings, FakeYouTube(), models)

    try:
        async with running(sessions, settings, stream_prefix, hung):
            broker = create_broker(settings, stream_prefix)
            try:
                await dispatch_once(sessions, broker, settings, stream_prefix)
            finally:
                await broker.shutdown()
            await asyncio.to_thread(hung_models.recognising.wait, 10)
            job = await the_job(sessions, JobStage.PROCESS_VIDEO)
            await age_lease(sessions, job.id)
            async with sessions.begin() as session:
                assert await reclaim_expired_leases(session, settings) == 1
        async with (
            running(sessions, settings, stream_prefix, replacement),
            running(sessions, settings, stream_prefix, general_worker(sessions, chat_model)),
        ):
            await dispatch_until_summarised(sessions, settings, stream_prefix, video_id)
    finally:
        hold.set()

    transcription = await the_job(sessions, JobStage.PROCESS_VIDEO)
    assert (transcription.status, transcription.attempts) == (JobStatus.SUCCEEDED, 2)
    assert hung_models.aligned == []
    assert len(models.recognised_seconds) == 3
    summary = await the_job(sessions, JobStage.SUMMARISE_VIDEO)  # one job, not two
    assert (summary.status, chat_model.calls) == (JobStatus.SUCCEEDED, 1)
    assert await stored_summaries(sessions, video_id) == ["A summary of the video."]
