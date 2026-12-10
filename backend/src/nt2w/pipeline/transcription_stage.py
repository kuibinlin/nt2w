"""The `process_video` job: download a video's audio, transcribe it, and store the transcript with the job's success.

One job does both, in one worker process, so no audio passes between jobs or
containers (OD-35, ADR-0008): the audio lives in the job's folder while the
block of `downloaded_audio` runs, and is removed when it ends.

Downloading and inference block, so they run in a thread while the job's
heartbeat keeps its lease on the event loop (spec §19.9). When the job is
cancelled, because its lease was lost or its worker is stopping, the thread is
told to stop, and does so at its next download progress report or before its
next model call.

Every line logged in that thread names the video and the job, so that the
worker's log shows a long job's progress: the download, then each chunk.

The transcript is stored in the transaction that completes the job, together
with the video's `summarise_video` job, so a transcript never lacks its
summary's job (spec §17.3). The video's length, measured on its audio, is
stored with them. A video whose transcript is complete already is not
downloaded again; only its summary job is queued (FR-08). A video with no
speech gets no summary job (`queue_summary`).
"""

import asyncio
import threading
import time
import uuid
import wave
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.asr.speech_models import AlignmentFailed, SpeechModelsOnce, TranscriptionStopped
from nt2w.asr.transcribe import transcribe
from nt2w.core.settings import JobSettings
from nt2w.download.failures import DownloadFailed, FailureReason
from nt2w.download.stage import downloaded_audio
from nt2w.download.youtube import AudioSource
from nt2w.jobs.service import JobPostponed, Lease, PermanentJobError, enqueue_job
from nt2w.jobs.tables import JobStage
from nt2w.jobs.worker import SaveResult, Work
from nt2w.transcription.reconciliation import AlignmentError
from nt2w.videos.transcripts import (
    Transcript,
    VideoNotFound,
    has_speech,
    read_video,
    record_duration,
    store_first_transcript,
)

logger = structlog.stdlib.get_logger(__name__)


@dataclass(frozen=True)
class TranscribedAudio:
    """A video's transcript, and the length of the audio it was made from."""

    transcript: Transcript
    duration_seconds: int


@dataclass(frozen=True)
class TranscriptionInput:
    """The video a transcription job is for."""

    video_id: uuid.UUID  # NT2W's video
    youtube_video_id: str


AudioFor = Callable[
    [TranscriptionInput, uuid.UUID, Callable[[], bool]], AbstractContextManager[Path]
]
"""The video's audio for the job with this ID, as a WAV file that exists while the block runs.

Blocking. It gives up with `TranscriptionStopped` when the third argument, `should_stop`, says so.
"""


def youtube_audio(settings: JobSettings, source: AudioSource) -> AudioFor:
    """Audio downloaded from YouTube into the job's own folder, removed when the block ends."""

    def audio_for(
        job_input: TranscriptionInput, job_id: uuid.UUID, should_stop: Callable[[], bool]
    ) -> AbstractContextManager[Path]:
        def stop_if_asked(fraction_done: float) -> None:
            # Raised inside yt-dlp's progress hook, it ends the download, and
            # `downloaded_audio` removes the folder on its way out.
            if should_stop():
                raise TranscriptionStopped

        return downloaded_audio(
            job_input.youtube_video_id, job_id, settings, source, on_progress=stop_if_asked
        )

    return audio_for


async def queue_summary(session: AsyncSession, video_id: uuid.UUID) -> None:
    """Queue the video's summary job, in the caller's transaction; nothing if one is active already.

    Nothing is queued for a video with no speech either: it has nothing to
    summarise, so it is done once its empty transcript is stored, and gets no
    summary and no delivery.
    """
    if not await has_speech(session, video_id):
        return
    await enqueue_job(
        session, JobStage.SUMMARISE_VIDEO, f"summarise_video:{video_id}", video_id=video_id
    )


def transcription_work(
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    models: SpeechModelsOnce,
    audio_for: AudioFor,
) -> Work:
    """The work of a `process_video` job, for the queue's worker (`jobs.worker.run_job`).

    A failure that would recur (an alignment the aligner refuses, a video
    YouTube refuses) fails the job at once; a video that is not available yet
    (a live stream) or a bot check postpones it; any other failure is retried.
    """

    async def transcribe_job(lease: Lease) -> SaveResult | None:
        job_input = await _find_input(sessions, lease)
        if job_input is None:
            # The transcript is complete already: a repeated job costs nothing
            # but makes sure the summary follows (spec §19.9, FR-08).
            video_id = lease.video_id
            assert video_id is not None  # _find_input refuses a job without one

            async def queue_summary_only(session: AsyncSession) -> None:
                await queue_summary(session, video_id)

            return queue_summary_only

        stop = threading.Event()
        try:
            transcribed = await asyncio.to_thread(
                _download_and_transcribe, job_input, lease.job_id, settings, models, audio_for, stop
            )
        except AlignmentFailed as error:
            raise PermanentJobError(f"alignment failed: {error}") from error
        except DownloadFailed as error:
            # A stream not yet recorded, or YouTube taking this server for a bot
            # (a block lasts up to an hour), is no fault of the video: wait,
            # without spending attempts on quick retries (ADR-0013).
            if error.available_later or error.reason == FailureReason.BLOCKED_AS_BOT:
                raise JobPostponed(f"download postponed: {error}") from error
            if error.retryable:
                raise
            raise PermanentJobError(f"download refused: {error}") from error
        finally:
            # Also when this coroutine is cancelled: the thread runs on, and stops
            # at its next check instead of finishing work nobody will save.
            stop.set()

        async def store_and_queue_summary(session: AsyncSession) -> None:
            try:
                await store_first_transcript(session, job_input.video_id, transcribed.transcript)
            # Neither would change on a retry, which would only download and transcribe again.
            except (VideoNotFound, AlignmentError) as error:
                raise PermanentJobError(f"transcript not stored: {error!r}") from error
            await record_duration(session, job_input.video_id, transcribed.duration_seconds)
            await queue_summary(session, job_input.video_id)

        return store_and_queue_summary

    return transcribe_job


async def _find_input(
    sessions: async_sessionmaker[AsyncSession], lease: Lease
) -> TranscriptionInput | None:
    """The job's video, or None when its transcript is complete already.

    Raises:
        PermanentJobError: the job names no video, or its video does not exist.
    """
    if lease.video_id is None:
        raise PermanentJobError("a process_video job must name its video")
    async with sessions() as session:
        video = await read_video(session, lease.video_id)
    if video is None:
        raise PermanentJobError(f"video {lease.video_id} does not exist")
    if video.transcript_complete:
        return None
    return TranscriptionInput(lease.video_id, video.youtube_video_id)


def _download_and_transcribe(
    job_input: TranscriptionInput,
    job_id: uuid.UUID,
    settings: JobSettings,
    models: SpeechModelsOnce,
    audio_for: AudioFor,
    stop: threading.Event,
) -> TranscribedAudio:
    if stop.is_set():
        raise TranscriptionStopped
    with structlog.contextvars.bound_contextvars(
        job_id=str(job_id), youtube_video_id=job_input.youtube_video_id
    ):
        logger.info("downloading audio")
        download_started = time.monotonic()
        with audio_for(job_input, job_id, stop.is_set) as audio_path:
            logger.info("audio downloaded", seconds=round(time.monotonic() - download_started, 1))
            with wave.open(str(audio_path), "rb") as audio:
                duration_seconds = round(audio.getnframes() / audio.getframerate())
            transcript = transcribe(audio_path, models, settings, should_stop=stop.is_set)
            return TranscribedAudio(transcript, duration_seconds)
