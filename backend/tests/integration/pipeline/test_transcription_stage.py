"""The `process_video` job, with real PostgreSQL, FFmpeg and fake models (WI-014, WI-017).

The work downloads (through a fake source) or is handed a WAV file, decodes it
with FFmpeg, and recognises it with models that can be held mid-inference, so
that a test can look at the lease, take the job away or stop the worker while
a thread is busy. Its result is the transcript and the video's summary job,
committed with the job's success (WI-017).
"""

import asyncio
import math
import shutil
import struct
import threading
import uuid
import wave
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

import pytest
import structlog
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from structlog.testing import capture_logs

from nt2w.asr.speech_models import AlignmentFailed
from nt2w.core.settings import JobSettings
from nt2w.download.failures import DownloadFailed, FailureReason
from nt2w.download.youtube import Approve, ProgressCallback
from nt2w.jobs.service import claim_job, enqueue_job, reclaim_expired_leases
from nt2w.jobs.tables import JobStage, JobStatus, OutboxEvent, ProcessingJob
from nt2w.jobs.worker import Work, run_job
from nt2w.pipeline.transcription_stage import (
    AudioFor,
    TranscriptionInput,
    transcription_work,
    youtube_audio,
)
from nt2w.transcription.reconciliation import TimedToken
from nt2w.transcription.segments import Segment
from nt2w.videos.tables import Video
from nt2w.videos.transcripts import Transcript, read_transcript, store_transcript
from tests.integration.conftest import add_discovered_video
from tests.integration.jobs.harness import age_lease, load_job, make_due, wait_until
from tests.unit.asr.fakes import CountingLoader, FakeSpeechModels, models_once, said

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg is not installed")

Sessions = async_sessionmaker[AsyncSession]

YOUTUBE_ID = "AAAAAAAAAAA"
AUDIO_SECONDS = 25  # three chunks of at most ten seconds


def write_tone(path: Path, seconds: float = AUDIO_SECONDS, rate: int = 16_000) -> Path:
    frames = b"".join(
        struct.pack("<h", round(8_000 * math.sin(2 * math.pi * 220 * i / rate)))
        for i in range(round(seconds * rate))
    )
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(frames)
    return path


@pytest.fixture
def settings(job_settings: JobSettings, tmp_path: Path) -> JobSettings:
    return job_settings.model_copy(
        update={"transcription_chunk_seconds": 10, "download_folder": tmp_path / "jobs"}
    )


@pytest.fixture
def wav(tmp_path: Path) -> Path:
    return write_tone(tmp_path / "audio.wav")


async def add_video(sessions: Sessions) -> uuid.UUID:
    async with sessions.begin() as session:
        return await add_discovered_video(await session.connection(), YOUTUBE_ID)


async def enqueue_transcription(sessions: Sessions, video_id: uuid.UUID) -> uuid.UUID:
    async with sessions.begin() as session:
        job_id = await enqueue_job(
            session, JobStage.PROCESS_VIDEO, f"process_video:{video_id}", video_id=video_id
        )
    assert job_id is not None
    return job_id


async def summary_jobs(sessions: Sessions, video_id: uuid.UUID) -> list[ProcessingJob]:
    """The video's summary jobs, each checked to have its outbox event."""
    async with sessions() as session:
        jobs = list(
            await session.scalars(
                select(ProcessingJob).where(
                    ProcessingJob.stage == JobStage.SUMMARISE_VIDEO,
                    ProcessingJob.video_id == video_id,
                )
            )
        )
        for job in jobs:
            assert await session.get(OutboxEvent, job.id) is not None
    return jobs


async def stored_segments(sessions: Sessions, video_id: uuid.UUID) -> int:
    async with sessions() as session:
        transcript = await read_transcript(session, video_id)
    return 0 if transcript is None else len(transcript.segments)


async def stored_duration(sessions: Sessions, video_id: uuid.UUID) -> int | None:
    async with sessions() as session:
        return await session.scalar(select(Video.duration_seconds).where(Video.id == video_id))


def given_file(path: Path) -> AudioFor:
    """An audio provider that hands every job the same file, instead of downloading."""

    @contextmanager
    def audio_for(
        job_input: TranscriptionInput, job_id: uuid.UUID, should_stop: Callable[[], bool]
    ) -> Iterator[Path]:
        yield path

    return audio_for


def must_not_download(
    job_input: TranscriptionInput, job_id: uuid.UUID, should_stop: Callable[[], bool]
) -> AbstractContextManager[Path]:
    raise AssertionError("downloaded a video that needed nothing")


ONE_SEGMENT = Transcript(
    language="en",
    segments=(Segment("Hello.", 0, 500, tokens=(TimedToken("Hello", 0, 500),)),),
    truncated=False,
    asr_model="test-asr-model",
    aligner_model="test-aligner-model",
)


def three_sentences(
    hold: threading.Event | None = None, align_error: Exception | None = None
) -> FakeSpeechModels:
    return FakeSpeechModels(
        [said("One."), said("Two."), said("Three.")], hold=hold, align_error=align_error
    )


def work_for(
    sessions: Sessions, settings: JobSettings, models: FakeSpeechModels, audio_for: AudioFor
) -> tuple[Work, CountingLoader]:
    once, loader = models_once(models)
    return transcription_work(sessions, settings, once, audio_for), loader


async def test_c3_a_downloaded_video_is_transcribed_and_saved_with_the_jobs_success(
    sessions: Sessions, settings: JobSettings, tmp_path: Path
) -> None:
    class FakeYouTube:
        def download(
            self,
            video_id: str,
            folder: Path,
            approve: Approve,
            on_progress: ProgressCallback | None = None,
        ) -> Path:
            return write_tone(folder / "downloaded.wav", rate=44_100)

    video_id = await add_video(sessions)
    job_id = await enqueue_transcription(sessions, video_id)
    models = three_sentences()
    work, loader = work_for(sessions, settings, models, youtube_audio(settings, FakeYouTube()))

    await run_job(sessions, settings, job_id, work)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.SUCCEEDED, 1)
    async with sessions() as session:
        transcript = await read_transcript(session, video_id)
    assert transcript is not None
    assert [segment.text for segment in transcript.segments] == ["One.", "Two.", "Three."]
    assert (transcript.language, transcript.truncated) == ("en", False)
    assert len(models.recognised_seconds) == 3 and loader.loads == 1
    # The RSS feed gives no length; the audio gave it (resampled from 44.1 kHz).
    assert await stored_duration(sessions, video_id) == AUDIO_SECONDS
    # The job's folder, with the audio, is gone (FR-07).
    assert list((tmp_path / "jobs").iterdir()) == []
    # The summary follows: its job was committed with the transcript (WI-017 C1).
    [summary_job] = await summary_jobs(sessions, video_id)
    assert (summary_job.status, summary_job.job_key) == (
        JobStatus.QUEUED,
        f"summarise_video:{video_id}",
    )


async def test_a_length_the_source_gave_is_kept(
    sessions: Sessions, settings: JobSettings, wav: Path
) -> None:
    video_id = await add_video(sessions)
    async with sessions.begin() as session:
        await session.execute(
            update(Video).where(Video.id == video_id).values(duration_seconds=1_234)
        )
    job_id = await enqueue_transcription(sessions, video_id)
    work, _ = work_for(sessions, settings, three_sentences(), given_file(wav))

    await run_job(sessions, settings, job_id, work)

    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED
    assert await stored_duration(sessions, video_id) == 1_234


async def test_the_jobs_progress_is_logged_with_its_video_and_job_from_download_to_transcript(
    sessions: Sessions, settings: JobSettings, tmp_path: Path
) -> None:
    class FakeYouTube:
        def download(
            self,
            video_id: str,
            folder: Path,
            approve: Approve,
            on_progress: ProgressCallback | None = None,
        ) -> Path:
            return write_tone(folder / "downloaded.wav")

    video_id = await add_video(sessions)
    job_id = await enqueue_transcription(sessions, video_id)
    work, _ = work_for(
        sessions, settings, three_sentences(), youtube_audio(settings, FakeYouTube())
    )

    with capture_logs(processors=[structlog.contextvars.merge_contextvars]) as logs:
        await run_job(sessions, settings, job_id, work)

    progress = [entry for entry in logs if entry.get("youtube_video_id") == YOUTUBE_ID]
    assert [entry["event"] for entry in progress] == [
        "downloading audio",
        "audio downloaded",
        "audio split into chunks",
        "speech models ready",
        "chunk transcribed",
        "chunk transcribed",
        "chunk transcribed",
        "transcript built",
    ]
    assert all(entry["job_id"] == str(job_id) for entry in progress)
    # The binding ends with the thread's work: the worker's own last line is not inside it.
    assert logs[-1]["event"] == "job succeeded"
    assert "youtube_video_id" not in logs[-1]


async def test_gate_the_lease_is_extended_while_inference_blocks_a_thread(
    sessions: Sessions, settings: JobSettings, wav: Path
) -> None:
    video_id = await add_video(sessions)
    job_id = await enqueue_transcription(sessions, video_id)
    hold = threading.Event()
    models = three_sentences(hold=hold)
    work, _ = work_for(sessions, settings, models, given_file(wav))

    worker = asyncio.create_task(run_job(sessions, settings, job_id, work))
    try:
        await asyncio.to_thread(models.recognising.wait, 10)
        claimed = await load_job(sessions, job_id)
        assert claimed.lease_expires_at is not None

        async def lease_was_extended() -> bool:
            job = await load_job(sessions, job_id)
            assert job.lease_expires_at is not None and claimed.lease_expires_at is not None
            return job.lease_expires_at > claimed.lease_expires_at

        await wait_until(lease_was_extended)
        assert models.recognised_seconds == []  # still inside the first recognition
    finally:
        hold.set()
    await asyncio.wait_for(worker, timeout=20)

    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED
    assert await stored_segments(sessions, video_id) == 3


async def test_c2_a_job_taken_away_mid_inference_stops_at_the_next_model_call_and_saves_nothing(
    sessions: Sessions, settings: JobSettings, wav: Path
) -> None:
    video_id = await add_video(sessions)
    job_id = await enqueue_transcription(sessions, video_id)
    hold = threading.Event()
    models = three_sentences(hold=hold)
    work, _ = work_for(sessions, settings, models, given_file(wav))

    worker = asyncio.create_task(run_job(sessions, settings, job_id, work))
    try:
        await asyncio.to_thread(models.recognising.wait, 10)
        await age_lease(sessions, job_id)
        async with sessions.begin() as session:
            await reclaim_expired_leases(session, settings)
        await make_due(sessions, job_id)
        async with sessions.begin() as session:
            assert await claim_job(session, job_id, settings) is not None
        # The first worker's heartbeat finds the job gone and cancels its work.
        await asyncio.wait_for(worker, timeout=10)
    finally:
        hold.set()

    await asyncio.sleep(0.5)  # time for the thread to reach its next model call
    assert len(models.recognised_seconds) == 1
    assert models.aligned == []
    assert await stored_segments(sessions, video_id) == 0
    assert await summary_jobs(sessions, video_id) == []


async def test_ac31_a_stopping_worker_stops_inference_and_gives_the_job_back(
    sessions: Sessions, settings: JobSettings, wav: Path
) -> None:
    video_id = await add_video(sessions)
    job_id = await enqueue_transcription(sessions, video_id)
    hold = threading.Event()
    models = three_sentences(hold=hold)
    work, _ = work_for(sessions, settings, models, given_file(wav))
    stop = asyncio.Event()

    worker = asyncio.create_task(run_job(sessions, settings, job_id, work, stop))
    try:
        await asyncio.to_thread(models.recognising.wait, 10)
        stop.set()
        await asyncio.wait_for(worker, timeout=10)
    finally:
        hold.set()

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.QUEUED, 0)
    await asyncio.sleep(0.5)
    assert models.aligned == []
    assert await stored_segments(sessions, video_id) == 0


class SlowYouTube:
    """A download that reports progress until it is stopped, or for ten seconds."""

    def __init__(self) -> None:
        self.started = threading.Event()
        self.ended = threading.Event()

    def download(
        self,
        video_id: str,
        folder: Path,
        approve: Approve,
        on_progress: ProgressCallback | None = None,
    ) -> Path:
        assert on_progress is not None
        try:
            (folder / "partial.webm").write_bytes(b"part of the audio")
            self.started.set()
            for _ in range(200):
                on_progress(0.5)
                threading.Event().wait(0.05)
            return write_tone(folder / "downloaded.wav")
        finally:
            self.ended.set()


async def test_ac31_a_stopping_worker_stops_the_download_and_removes_its_folder(
    sessions: Sessions, settings: JobSettings, tmp_path: Path
) -> None:
    video_id = await add_video(sessions)
    job_id = await enqueue_transcription(sessions, video_id)
    youtube = SlowYouTube()
    work, loader = work_for(sessions, settings, three_sentences(), youtube_audio(settings, youtube))
    stop = asyncio.Event()

    worker = asyncio.create_task(run_job(sessions, settings, job_id, work, stop))
    await asyncio.to_thread(youtube.started.wait, 10)
    stop.set()
    await asyncio.wait_for(worker, timeout=10)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.QUEUED, 0)
    # The download gives up at its next progress report, long before its ten seconds.
    assert await asyncio.to_thread(youtube.ended.wait, 2)
    await wait_until(lambda: _is_empty(tmp_path / "jobs"))
    assert loader.loads == 0


async def _is_empty(folder: Path) -> bool:
    return not any(folder.iterdir())


async def test_a_job_whose_video_does_not_exist_fails_at_once_without_downloading(
    sessions: Sessions, settings: JobSettings
) -> None:
    job_id = await enqueue_transcription(sessions, uuid.uuid4())  # no such video
    work, loader = work_for(sessions, settings, three_sentences(), must_not_download)

    await run_job(sessions, settings, job_id, work)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.FAILED, 1)
    assert job.last_error is not None and job.last_error.endswith("does not exist")
    assert loader.loads == 0


async def test_a_transcript_that_cannot_be_stored_fails_the_job_at_once(
    sessions: Sessions, settings: JobSettings, wav: Path
) -> None:
    """Storing would fail the same way again, so a retry would only transcribe again."""
    video_id = await add_video(sessions)
    job_id = await enqueue_transcription(sessions, video_id)
    hold = threading.Event()
    models = three_sentences(hold=hold)
    work, _ = work_for(sessions, settings, models, given_file(wav))

    worker = asyncio.create_task(run_job(sessions, settings, job_id, work))
    try:
        await asyncio.to_thread(models.recognising.wait, 10)
        async with sessions.begin() as session:  # the video goes while it is transcribed
            await session.execute(delete(Video).where(Video.id == video_id))
    finally:
        hold.set()
    await asyncio.wait_for(worker, timeout=20)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.FAILED, 1)
    assert job.last_error is not None and job.last_error.startswith(
        "PermanentJobError: transcript not stored: VideoNotFound"
    )
    assert await summary_jobs(sessions, video_id) == []


async def test_ac23_an_alignment_failure_fails_the_job_at_once_and_saves_nothing(
    sessions: Sessions, settings: JobSettings, wav: Path
) -> None:
    video_id = await add_video(sessions)
    job_id = await enqueue_transcription(sessions, video_id)
    models = three_sentences(align_error=AlignmentFailed("the aligner cannot time 'Klingon'"))
    work, _ = work_for(sessions, settings, models, given_file(wav))

    await run_job(sessions, settings, job_id, work)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.FAILED, 1)
    assert job.last_error == (
        "PermanentJobError: alignment failed: the aligner cannot time 'Klingon'"
    )
    assert await stored_segments(sessions, video_id) == 0


async def test_c1_a_video_with_a_complete_transcript_is_not_downloaded_and_its_summary_is_queued(
    sessions: Sessions, settings: JobSettings
) -> None:
    """AC-07 for this stage: a repeated job costs no download and no model (spec §19.9, FR-08)."""
    video_id = await add_video(sessions)
    async with sessions.begin() as session:
        await store_transcript(session, video_id, ONE_SEGMENT)
    job_id = await enqueue_transcription(sessions, video_id)
    work, loader = work_for(sessions, settings, three_sentences(), must_not_download)

    await run_job(sessions, settings, job_id, work)

    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED
    assert loader.loads == 0
    async with sessions() as session:
        assert await read_transcript(session, video_id) == ONE_SEGMENT
    assert len(await summary_jobs(sessions, video_id)) == 1


async def test_wi017_a_video_with_no_speech_is_transcribed_and_gets_no_summary_job(
    sessions: Sessions, settings: JobSettings, wav: Path
) -> None:
    """Music or silence: the recogniser hears no words in any chunk (spec §19.6), and nothing fails."""
    video_id = await add_video(sessions)
    job_id = await enqueue_transcription(sessions, video_id)
    models = FakeSpeechModels([said("", language=None)] * 3)
    work, _ = work_for(sessions, settings, models, given_file(wav))

    await run_job(sessions, settings, job_id, work)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts, job.last_error) == (JobStatus.SUCCEEDED, 1, None)
    async with sessions() as session:
        transcript = await read_transcript(session, video_id)
    assert transcript is not None
    assert (transcript.segments, transcript.language) == ((), None)
    # There is nothing to summarise, so no summary job follows.
    assert await summary_jobs(sessions, video_id) == []


async def test_wi017_a_repeated_job_for_a_video_with_no_speech_queues_no_summary_job(
    sessions: Sessions, settings: JobSettings
) -> None:
    video_id = await add_video(sessions)
    async with sessions.begin() as session:
        await store_transcript(
            session, video_id, Transcript(None, (), False, "test-asr-model", "test-aligner-model")
        )
    job_id = await enqueue_transcription(sessions, video_id)
    work, loader = work_for(sessions, settings, three_sentences(), must_not_download)

    await run_job(sessions, settings, job_id, work)

    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED
    assert loader.loads == 0
    assert await summary_jobs(sessions, video_id) == []


@pytest.mark.parametrize(
    ("reason", "status", "attempts"),
    [
        (FailureReason.PRIVATE, JobStatus.FAILED, 1),
        (FailureReason.DOWNLOAD_FAILED, JobStatus.RETRY_WAIT, 1),
        # Postponed (ADR-0013): waiting, with the attempt not counted.
        (FailureReason.LIVE, JobStatus.RETRY_WAIT, 0),
        (FailureReason.UPCOMING, JobStatus.RETRY_WAIT, 0),
        (FailureReason.BLOCKED_AS_BOT, JobStatus.RETRY_WAIT, 0),
    ],
)
async def test_c3_a_refused_download_fails_at_once_a_transient_one_is_retried_and_a_live_one_waits(
    sessions: Sessions,
    settings: JobSettings,
    reason: FailureReason,
    status: JobStatus,
    attempts: int,
) -> None:
    video_id = await add_video(sessions)
    job_id = await enqueue_transcription(sessions, video_id)

    def refused(
        job_input: TranscriptionInput, job_id: uuid.UUID, should_stop: Callable[[], bool]
    ) -> AbstractContextManager[Path]:
        raise DownloadFailed(reason)

    work, loader = work_for(sessions, settings, three_sentences(), refused)
    await run_job(sessions, settings, job_id, work)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (status, attempts)
    assert loader.loads == 0
    assert await summary_jobs(sessions, video_id) == []
