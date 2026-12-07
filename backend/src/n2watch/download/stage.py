"""The download stage: a video's audio as 16 kHz mono WAV, kept only while the job that needs it runs.

Each job works in a folder named after its job ID, never the video ID, so two
jobs for one video cannot delete each other's files (spec FR-07, sections
15, 19.8 and 19.9). Inside it, each attempt has a folder of its own: an
attempt whose lease expired may still be running, and must not touch the
files of the attempt that took the job over. The attempt's folder is removed
when its block ends, however it ends; a worker killed before it could clean
up leaves one that `remove_abandoned_job_folders` sweeps later.
"""

import contextlib
import os
import shutil
import stat
import tempfile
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


class UnsafeDownloadFolder(Exception):
    """The configured download folder is not this user's own, or others may write to it."""


@contextmanager
def downloaded_audio(
    video_id: str,
    job_id: UUID,
    settings: JobSettings,
    source: AudioSource,
    on_progress: ProgressCallback | None = None,
) -> Iterator[Path]:
    """Download a video's audio for one job and yield it as 16 kHz mono WAV.

    The worker uses the audio inside the block; the attempt's folder, and the
    audio with it, is removed when the block ends:

        with downloaded_audio(video_id, job.id, settings, source) as audio_path:
            transcribe(audio_path)

    Blocking: downloads and FFmpeg run in this thread.

    Raises:
        DownloadFailed: the video was refused before download, or the download
            or conversion failed; its properties say whether to try again.
        UnsafeDownloadFolder: the configured folder is not safe to work in.
    """
    if not is_video_id(video_id):
        raise DownloadFailed(FailureReason.INVALID_VIDEO_ID)
    max_duration_seconds = settings.download_max_duration_minutes * 60

    def approve(details: VideoDetails) -> None:
        check_before_download(details, max_duration_seconds)

    folder = _make_attempt_folder(settings.download_folder, job_id)
    try:
        downloaded = source.download(video_id, folder, approve, on_progress)
        audio_path = folder / AUDIO_FILE_NAME
        convert_for_recognition(
            downloaded, audio_path, timeout_seconds=settings.download_conversion_timeout_seconds
        )
        yield audio_path
    finally:
        _remove_attempt_folder(folder)


def remove_abandoned_job_folders(settings: JobSettings, now: datetime) -> int:
    """Remove job folders in which nothing has changed for the configured age; return how many.

    A running attempt last changes its folder when its audio is written, so
    the age must exceed the longest download and transcription; the settings
    check that at start-up. Only folders named like a job ID are removed, so a
    wrongly configured download folder cannot lose anything else.
    """
    download_folder = settings.download_folder
    if not download_folder.is_dir():
        return 0
    cutoff = (now - timedelta(hours=settings.download_abandoned_folder_hours)).timestamp()
    removed = 0
    for job_folder in download_folder.iterdir():
        if not _is_job_id(job_folder.name) or job_folder.is_symlink() or not job_folder.is_dir():
            continue
        try:
            last_change = max(path.stat().st_mtime for path in [job_folder, *job_folder.iterdir()])
            if last_change < cutoff:
                shutil.rmtree(job_folder)
                removed += 1
        except FileNotFoundError:
            continue  # its job ended and removed it while the sweep was looking
        except OSError as error:
            logger.error("job folder not removed", job_folder=job_folder.name, error=str(error))
    return removed


def _make_attempt_folder(download_folder: Path, job_id: UUID) -> Path:
    _ensure_private(download_folder)
    job_folder = download_folder / str(job_id)
    job_folder.mkdir(mode=0o700, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="attempt-", dir=job_folder))


def _ensure_private(download_folder: Path) -> None:
    """Make the download folder, or check that an existing one is this user's alone to write to.

    Another local user who owned it could swap a job's files for their own
    audio, which would then be transcribed for every subscriber.
    """
    download_folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    status = download_folder.lstat()
    is_private = (
        stat.S_ISDIR(status.st_mode)
        and status.st_uid == os.getuid()
        and not status.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
    )
    if not is_private:
        raise UnsafeDownloadFolder(
            f"{download_folder} must be a folder owned by this user that no one else can write to"
        )


def _remove_attempt_folder(folder: Path) -> None:
    """Remove the attempt's folder, then its job's folder if no other attempt is in it.

    A failure is logged and left to the sweep: raising here would hide the
    job's own outcome, or fail a job whose result is already saved.
    """
    try:
        shutil.rmtree(folder)
    except OSError as error:
        logger.error("job folder not removed", job_folder=folder.parent.name, error=str(error))
        return
    # Fails while another attempt of this job is still using it, or left files for the sweep.
    with contextlib.suppress(OSError):
        folder.parent.rmdir()


def _is_job_id(name: str) -> bool:
    try:
        return str(UUID(name)) == name
    except ValueError:
        return False
