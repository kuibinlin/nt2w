"""The download stage: a job's own folder, refusals before download, and clean-up whatever happens.

The source is a fake that writes a synthetic WAV; conversion runs the real
FFmpeg, so the tests that need converted audio are skipped without it.
"""

import os
import shutil
import stat
import uuid
import wave
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import SecretStr

from n2watch.core.settings import JobSettings
from n2watch.download.checks import VideoDetails
from n2watch.download.failures import DownloadFailed, FailureReason
from n2watch.download.stage import downloaded_audio, remove_abandoned_job_folders
from n2watch.download.youtube import Approve, ProgressCallback
from tests.conftest import UNREACHABLE_DATABASE_URL, CapturedLogs
from tests.unit.download.conftest import needs_ffmpeg, write_tone

VIDEO_ID = "dQw4w9WgXcQ"
ORDINARY = VideoDetails(
    live_status="not_live", duration_seconds=600.0, availability="public", language="en"
)


class FakeSource:
    """An AudioSource that approves the given details and writes a short tone, or fails."""

    def __init__(
        self,
        details: VideoDetails = ORDINARY,
        write: Callable[[Path], object] = write_tone,
        failure: DownloadFailed | None = None,
    ) -> None:
        self.details = details
        self.write = write
        self.failure = failure
        self.calls: list[tuple[str, Path]] = []

    def download(
        self,
        video_id: str,
        folder: Path,
        approve: Approve,
        on_progress: ProgressCallback | None = None,
    ) -> Path:
        self.calls.append((video_id, folder))
        approve(self.details)
        if self.failure:
            raise self.failure
        if on_progress:
            on_progress(1.0)
        path = folder / "source.wav"
        self.write(path)
        return path


@pytest.fixture
def settings(tmp_path: Path) -> JobSettings:
    return JobSettings(
        database_url=SecretStr(UNREACHABLE_DATABASE_URL),
        redis_url=SecretStr("redis://127.0.0.1:1/0"),
        download_folder=tmp_path / "jobs",
        download_max_duration_minutes=60,
    )


def failure_of(
    settings: JobSettings, source: FakeSource, video_id: str = VIDEO_ID
) -> DownloadFailed:
    with (
        pytest.raises(DownloadFailed) as caught,
        downloaded_audio(video_id, uuid.uuid4(), settings, source),
    ):
        pytest.fail("the block must not run")
    return caught.value


def job_folders(settings: JobSettings) -> list[Path]:
    return list(settings.download_folder.iterdir())


@needs_ffmpeg
def test_c4_c5_the_audio_is_16_khz_mono_wav_in_the_jobs_folder_until_the_block_ends(
    settings: JobSettings,
) -> None:
    job_id = uuid.uuid4()
    progress: list[float] = []

    with downloaded_audio(VIDEO_ID, job_id, settings, FakeSource(), progress.append) as audio:
        assert audio == settings.download_folder / str(job_id) / "audio.wav"
        with wave.open(str(audio), "rb") as read:
            assert (read.getframerate(), read.getnchannels()) == (16_000, 1)
        assert stat.S_IMODE(audio.parent.stat().st_mode) == 0o700

    assert not audio.parent.exists()
    assert job_folders(settings) == []
    assert progress == [1.0]


@pytest.mark.parametrize(
    ("details", "reason"),
    [
        (VideoDetails("is_live", None, "public", None), FailureReason.LIVE),
        (VideoDetails("is_upcoming", None, "public", None), FailureReason.UPCOMING),
        (VideoDetails("not_live", 3601.0, "public", "en"), FailureReason.TOO_LONG),
        (VideoDetails("not_live", 600.0, "public", "fr"), FailureReason.UNSUPPORTED_LANGUAGE),
    ],
)
def test_c2_c5_a_refused_video_is_not_downloaded_and_leaves_no_folder(
    settings: JobSettings, details: VideoDetails, reason: FailureReason
) -> None:
    """The maximum comes from the settings: 60 minutes here."""
    source = FakeSource(details)

    failure = failure_of(settings, source)

    assert (failure.reason, failure.retryable) == (reason, False)
    assert job_folders(settings) == []


@pytest.mark.parametrize("video_id", ["../../../etc", "dQw4w9WgXcQ\n", "--exec=sh x"])
def test_c1_a_hostile_video_id_is_refused_before_any_folder_or_request(
    settings: JobSettings, video_id: str
) -> None:
    source = FakeSource()

    failure = failure_of(settings, source, video_id)

    assert failure.reason == FailureReason.INVALID_VIDEO_ID
    assert not failure.retryable
    assert source.calls == []
    assert not settings.download_folder.exists()


def test_c5_a_failed_download_leaves_no_folder(settings: JobSettings) -> None:
    source = FakeSource(failure=DownloadFailed(FailureReason.BLOCKED_AS_BOT))

    failure = failure_of(settings, source)

    assert failure.retryable
    assert job_folders(settings) == []


def test_c5_a_failed_conversion_leaves_no_folder(settings: JobSettings) -> None:
    """Retryable whether FFmpeg cannot read the file or is not installed."""
    source = FakeSource(write=lambda path: path.write_bytes(b"cut short"))

    failure = failure_of(settings, source)

    assert (failure.reason, failure.retryable) == (FailureReason.CONVERSION_FAILED, True)
    assert job_folders(settings) == []


@needs_ffmpeg
def test_c5_a_crash_in_the_callers_block_still_removes_the_folder(settings: JobSettings) -> None:
    with (
        pytest.raises(RuntimeError, match="transcription crashed"),
        downloaded_audio(VIDEO_ID, uuid.uuid4(), settings, FakeSource()),
    ):
        raise RuntimeError("transcription crashed")

    assert job_folders(settings) == []


@needs_ffmpeg
def test_c5_files_an_earlier_attempt_of_the_job_left_are_replaced(settings: JobSettings) -> None:
    job_id = uuid.uuid4()
    leftover = settings.download_folder / str(job_id) / "source.webm.part"
    leftover.parent.mkdir(parents=True)
    leftover.write_bytes(b"from a killed attempt")

    with downloaded_audio(VIDEO_ID, job_id, settings, FakeSource()) as audio:
        assert sorted(path.name for path in audio.parent.iterdir()) == ["audio.wav", "source.wav"]


@needs_ffmpeg
def test_c5_two_jobs_for_one_video_have_their_own_folders(settings: JobSettings) -> None:
    with downloaded_audio(VIDEO_ID, uuid.uuid4(), settings, FakeSource()) as first:
        with downloaded_audio(VIDEO_ID, uuid.uuid4(), settings, FakeSource()) as second:
            assert first.parent != second.parent
        assert first.exists()
        assert not second.parent.exists()


def test_c5_a_folder_that_cannot_be_removed_is_logged_and_hides_nothing(
    settings: JobSettings, monkeypatch: pytest.MonkeyPatch, captured_logs: CapturedLogs
) -> None:
    def cannot_remove(path: Path) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(shutil, "rmtree", cannot_remove)
    source = FakeSource(failure=DownloadFailed(FailureReason.PRIVATE))

    failure = failure_of(settings, source)

    assert failure.reason == FailureReason.PRIVATE
    [line] = [line for line in captured_logs.lines() if line["event"] == "job folder not removed"]
    assert line["level"] == "error"
    assert line["job_folder"] == source.calls[0][1].name


def test_c5_the_sweep_removes_only_job_folders_older_than_the_configured_age(
    settings: JobSettings,
) -> None:
    now = datetime(2026, 12, 8, 12, tzinfo=UTC)
    download_folder = settings.download_folder
    download_folder.mkdir()

    def made(name: str, age: timedelta, *, folder: bool = True) -> Path:
        path = download_folder / name
        if folder:
            path.mkdir()
            (path / "audio.wav").write_bytes(b"audio")
        else:
            path.write_bytes(b"not a folder")
        moment = (now - age).timestamp()
        os.utime(path, (moment, moment))
        return path

    abandoned = made(str(uuid.uuid4()), timedelta(hours=25))
    running = made(str(uuid.uuid4()), timedelta(hours=23))
    not_a_job = made("keep-me", timedelta(days=30))
    upper_case_id = made(str(uuid.uuid4()).upper(), timedelta(days=30))
    a_file = made(str(uuid.uuid4()), timedelta(days=30), folder=False)

    assert remove_abandoned_job_folders(settings, now) == 1

    assert not abandoned.exists()
    assert running.exists() and not_a_job.exists() and upper_case_id.exists() and a_file.exists()


def test_the_sweep_does_nothing_when_no_job_has_run(settings: JobSettings) -> None:
    assert remove_abandoned_job_folders(settings, datetime(2026, 12, 8, tzinfo=UTC)) == 0
