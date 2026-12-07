"""The download stage: a video's audio as 16 kHz mono WAV, kept only while the job that needs it runs.

Each job works in a folder named after its job ID, never the video ID, so two
jobs for one video cannot delete each other's files; the folder is removed
when the job's block ends, however it ends (spec FR-07, sections 15, 19.8
and 19.9). A worker killed before it could clean up leaves a folder that
`remove_abandoned_job_folders` sweeps later.
"""

import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

import structlog

from n2watch.core.settings import JobSettings
from n2watch.download.checks import VideoDetails, check_before_download
from n2watch.download.conversion import convert_for_recognition
from n2watch.download.failures import DownloadFailed, FailureReason
from n2watch.download.video_ids import is_video_id
from n2watch.download.youtube import AudioSource, ProgressCallback

logger = structlog.stdlib.get_logger(__name__)

AUDIO_FILE_NAME = "audio.wav"


@contextmanager
def downloaded_audio(
    video_id: str,
    job_id: UUID,
    settings: JobSettings,
    source: AudioSource,
    on_progress: ProgressCallback | None = None,
) -> Iterator[Path]:
    """Download a video's audio for one job and yield it as 16 kHz mono WAV.

    The worker uses the audio inside the block; the job's folder, and the
    audio with it, is removed when the block ends:

        with downloaded_audio(video_id, job.id, settings, source) as audio_path:
            transcribe(audio_path)

    Blocking: downloads and FFmpeg run in this thread.

    Raises:
        DownloadFailed: the video was refused before download (permanent), or
            the download or conversion failed (`retryable` says which).
    """
    if not is_video_id(video_id):
        raise DownloadFailed(FailureReason.INVALID_VIDEO_ID)
    max_duration_seconds = settings.download_max_duration_minutes * 60

    def approve(details: VideoDetails) -> None:
        check_before_download(details, max_duration_seconds)

    folder = _make_empty_job_folder(settings.download_folder, job_id)
    try:
        downloaded = source.download(video_id, folder, approve, on_progress)
        audio_path = folder / AUDIO_FILE_NAME
        convert_for_recognition(
            downloaded, audio_path, timeout_seconds=settings.download_conversion_timeout_seconds
        )
        yield audio_path
    finally:
        _remove_job_folder(folder)


def remove_abandoned_job_folders(settings: JobSettings, now: datetime) -> int:
    """Remove job folders not changed for longer than the configured age, and return how many.

    Only folders named like a job ID are removed, so a wrongly configured
    download folder cannot lose anything else.
    """
    download_folder = settings.download_folder
    if not download_folder.is_dir():
        return 0
    cutoff = (now - timedelta(hours=settings.download_abandoned_folder_hours)).timestamp()
    removed = 0
    for folder in download_folder.iterdir():
        is_job_folder = folder.is_dir() and not folder.is_symlink() and _is_job_id(folder.name)
        if is_job_folder and folder.stat().st_mtime < cutoff:
            _remove_job_folder(folder)
            removed += 1
    return removed


def _make_empty_job_folder(download_folder: Path, job_id: UUID) -> Path:
    download_folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = download_folder / str(job_id)
    # An earlier attempt of this job that was killed left its files here.
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(mode=0o700)
    return folder


def _remove_job_folder(folder: Path) -> None:
    """Remove the folder; if that fails, log it and leave it to the sweep.

    Raising here would hide the job's own outcome, or fail a job whose result
    is already saved, for a folder the sweep removes later anyway.
    """
    try:
        shutil.rmtree(folder)
    except OSError as error:
        logger.error("job folder not removed", job_folder=folder.name, error=str(error))


def _is_job_id(name: str) -> bool:
    try:
        return str(UUID(name)) == name
    except ValueError:
        return False
