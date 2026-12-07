"""The transcription job: download a video's audio, transcribe it, and save the transcript with the job's success.

One job does both, in one worker process, so no audio passes between jobs or
containers (OD-35, ADR-0008): the audio lives in the job's folder while the
block of `downloaded_audio` runs, and is removed when it ends.

Downloading and inference block, so they run in a thread while the job's
heartbeat keeps its lease on the event loop (spec §19.9). When the job is
cancelled, because its lease was lost or its worker is stopping, the thread is
told to stop and does so before its next model call.

What the job is for, and how its transcript is saved, are passed in: the
pipeline's chaining (M3 slice 7) supplies them, and the tests use their own.
"""

import asyncio
import threading
import uuid
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.asr.speech_models import AlignmentFailed, SpeechModelsOnce, TranscriptionStopped
from n2watch.asr.transcribe import transcribe
from n2watch.core.settings import JobSettings
from n2watch.download.failures import DownloadFailed
from n2watch.download.stage import downloaded_audio
from n2watch.download.youtube import AudioSource
from n2watch.jobs.service import Lease, PermanentJobError
from n2watch.jobs.worker import SaveResult, Work
from n2watch.transcription.reconciliation import AlignmentError
from n2watch.videos.transcripts import Transcript, VideoNotFound


@dataclass(frozen=True)
class TranscriptionInput:
    """The video a transcription job is for."""

    video_id: uuid.UUID  # N2Watch's video
    youtube_video_id: str


FindInput = Callable[[Lease], Awaitable[TranscriptionInput | None]]
"""The job's video, or None when it needs no transcription (it has a complete transcript already)."""

AudioFor = Callable[
    [TranscriptionInput, uuid.UUID, Callable[[], bool]], AbstractContextManager[Path]
]
"""The video's audio for the job with this ID, as a file that exists while the block runs.

Blocking. It gives up with `TranscriptionStopped` when the third argument, `should_stop`, says so.
"""

SaveTranscript = Callable[[AsyncSession, uuid.UUID, Transcript], Awaitable[None]]
"""Store the video's transcript, in the caller's transaction (`videos.transcripts.store_transcript`)."""


def youtube_audio(settings: JobSettings, source: AudioSource) -> AudioFor:
    """Audio downloaded from YouTube into the job's own folder, removed when the block ends (WI-011)."""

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


def transcription_work(
    settings: JobSettings,
    models: SpeechModelsOnce,
    find_input: FindInput,
    audio_for: AudioFor,
    save: SaveTranscript,
) -> Work:
    """The work of a transcription job, for the queue's worker (`jobs.worker.run_job`).

    A video that needs no transcription is a no-op, so a repeated message costs
    nothing (spec §19.9). A failure that would recur (an alignment the aligner
    refuses, a video YouTube refuses) fails the job at once; any other is retried.
    """

    async def transcribe_job(lease: Lease) -> SaveResult | None:
        job_input = await find_input(lease)
        if job_input is None:
            return None
        stop = threading.Event()
        try:
            transcript = await asyncio.to_thread(
                _download_and_transcribe, job_input, lease.job_id, settings, models, audio_for, stop
            )
        except AlignmentFailed as error:
            raise PermanentJobError(f"alignment failed: {error}") from error
        except DownloadFailed as error:
            # A video that will be available later (a live stream) should wait
            # without spending attempts; the queue has no such outcome yet (M3 slice 7).
            if error.retryable or error.available_later:
                raise
            raise PermanentJobError(f"download refused: {error}") from error
        finally:
            # Also when this coroutine is cancelled: the thread runs on, and stops
            # at its next check instead of finishing work nobody will save.
            stop.set()

        async def save_transcript(session: AsyncSession) -> None:
            try:
                await save(session, job_input.video_id, transcript)
            # Neither would change on a retry, which would only download and transcribe again.
            except (VideoNotFound, AlignmentError) as error:
                raise PermanentJobError(f"transcript not stored: {error!r}") from error

        return save_transcript

    return transcribe_job


def _download_and_transcribe(
    job_input: TranscriptionInput,
    job_id: uuid.UUID,
    settings: JobSettings,
    models: SpeechModelsOnce,
    audio_for: AudioFor,
    stop: threading.Event,
) -> Transcript:
    if stop.is_set():
        raise TranscriptionStopped
    with audio_for(job_input, job_id, stop.is_set) as audio_path:
        return transcribe(audio_path, models, settings, should_stop=stop.is_set)
