"""WI-011 C4: FFmpeg turns the download into 16 kHz mono WAV, run without a shell (spec §19.3).

The tests marked needs_ffmpeg run the real FFmpeg and are skipped where it is
not installed; the others replace the process call.
"""

import subprocess
import wave
from pathlib import Path
from typing import Any

import pytest

from nt2w.download.conversion import SAMPLE_RATE_HZ, convert_for_recognition
from nt2w.download.failures import DownloadFailed, FailureReason
from tests.unit.download.conftest import needs_ffmpeg, write_tone


@needs_ffmpeg
def test_c4_any_audio_becomes_16_khz_mono_16_bit_wav(tmp_path: Path) -> None:
    source = tmp_path / "source.wav"
    write_tone(source, sample_rate_hz=44_100, channels=2, seconds=0.5)
    target = tmp_path / "audio.wav"

    convert_for_recognition(source, target, timeout_seconds=30)

    with wave.open(str(target), "rb") as audio:
        assert audio.getframerate() == SAMPLE_RATE_HZ
        assert audio.getnchannels() == 1
        assert audio.getsampwidth() == 2
        assert audio.getnframes() == pytest.approx(SAMPLE_RATE_HZ * 0.5, abs=50)


@needs_ffmpeg
def test_c4_a_file_ffmpeg_cannot_read_is_a_retryable_failure(tmp_path: Path) -> None:
    source = tmp_path / "source.webm"
    source.write_bytes(b"not audio at all")

    with pytest.raises(DownloadFailed) as caught:
        convert_for_recognition(source, tmp_path / "audio.wav", timeout_seconds=30)

    assert caught.value.reason == FailureReason.CONVERSION_FAILED
    assert caught.value.retryable
    assert caught.value.detail.startswith("ffmpeg exited")


def test_c4_a_missing_ffmpeg_is_a_retryable_failure(tmp_path: Path) -> None:
    with pytest.raises(DownloadFailed) as caught:
        convert_for_recognition(
            tmp_path / "source.webm",
            tmp_path / "audio.wav",
            timeout_seconds=30,
            ffmpeg=str(tmp_path / "no-such-ffmpeg"),
        )

    assert caught.value.reason == FailureReason.CONVERSION_FAILED
    assert caught.value.detail == "ffmpeg is not installed"
    assert caught.value.retryable


def test_c4_ffmpeg_running_too_long_is_a_retryable_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def too_slow(command: list[str], **options: Any) -> None:
        raise subprocess.TimeoutExpired(command, options["timeout"])

    monkeypatch.setattr(subprocess, "run", too_slow)

    with pytest.raises(DownloadFailed) as caught:
        convert_for_recognition(tmp_path / "s.webm", tmp_path / "a.wav", timeout_seconds=7)

    assert caught.value.reason == FailureReason.CONVERSION_FAILED
    assert caught.value.detail == "ffmpeg ran longer than 7 s"


def test_c4_ffmpeg_is_given_an_argument_list_no_shell_and_local_files_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[object, dict[str, Any]]] = []
    monkeypatch.setattr(
        subprocess, "run", lambda command, **options: calls.append((command, options))
    )
    source = tmp_path / "-i evil;rm -rf ~.webm"

    convert_for_recognition(source, tmp_path / "audio.wav", timeout_seconds=30)

    [(command, options)] = calls
    assert isinstance(command, list)
    assert "shell" not in options
    assert options["timeout"] == 30
    assert command[command.index("-protocol_whitelist") + 1] == "file"
    assert command[command.index("-i") + 1] == f"file:{source.resolve()}"
    assert command[-1] == f"file:{(tmp_path / 'audio.wav').resolve()}"
