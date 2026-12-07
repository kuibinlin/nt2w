"""C6 (WI-014): FFmpeg decodes any audio file into 16 kHz mono float32 samples (spec §19.3; Dongle's decoding tests)."""

import math
import shutil
import struct
import sys
import wave
from pathlib import Path

import pytest

from n2watch.asr.audio import decode_audio
from n2watch.asr.speech_models import TranscriptionError

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg is not installed")


def write_wav(path: Path, *, seconds: float, rate: int, channels: int) -> None:
    """A 440 Hz tone at half volume, 16-bit PCM."""
    frames = b"".join(
        struct.pack("<h", round(16_383 * math.sin(2 * math.pi * 440 * i / rate))) * channels
        for i in range(round(seconds * rate))
    )
    with wave.open(str(path), "wb") as file:
        file.setnchannels(channels)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(frames)


@needs_ffmpeg
def test_c6_any_wav_becomes_16khz_mono_float32(tmp_path: Path) -> None:
    source = tmp_path / "stereo.wav"
    write_wav(source, seconds=0.5, rate=44_100, channels=2)

    samples = decode_audio(source, timeout_seconds=30)

    assert samples.typecode == "f"
    assert abs(len(samples) - 8_000) <= 16  # half a second at 16 kHz, give or take resampling
    assert 0.4 < max(samples) <= 1.0


@needs_ffmpeg
def test_c6_a_file_ffmpeg_cannot_read_raises_a_transcription_error(tmp_path: Path) -> None:
    source = tmp_path / "not-audio.wav"
    source.write_text("this is not audio")

    with pytest.raises(TranscriptionError, match="ffmpeg could not decode"):
        decode_audio(source, timeout_seconds=30)


def test_c6_an_ffmpeg_error_names_no_path(tmp_path: Path) -> None:
    """The message is stored with the job and logged (spec §17.8)."""
    failing_ffmpeg = tmp_path / "failing-ffmpeg"
    failing_ffmpeg.write_text(
        f"#!{sys.executable}\nimport sys\n"
        "sys.stderr.write(sys.argv[sys.argv.index('-i') + 1] + ': Invalid data found\\n')\n"
        "sys.exit(1)\n"
    )
    failing_ffmpeg.chmod(0o700)

    with pytest.raises(TranscriptionError) as caught:
        decode_audio(tmp_path / "audio.wav", timeout_seconds=5, ffmpeg=str(failing_ffmpeg))

    assert str(caught.value) == "ffmpeg could not decode the audio: input: Invalid data found"


def test_c6_a_missing_ffmpeg_raises_a_transcription_error(tmp_path: Path) -> None:
    with pytest.raises(TranscriptionError, match="not installed"):
        decode_audio(tmp_path / "audio.wav", timeout_seconds=30, ffmpeg=str(tmp_path / "no-ffmpeg"))


def test_c6_ffmpeg_that_runs_too_long_raises_a_transcription_error(tmp_path: Path) -> None:
    slow_ffmpeg = tmp_path / "slow-ffmpeg"
    slow_ffmpeg.write_text(f"#!{sys.executable}\nimport time\ntime.sleep(30)\n")
    slow_ffmpeg.chmod(0o700)

    with pytest.raises(TranscriptionError, match="longer than 1 s"):
        decode_audio(tmp_path / "audio.wav", timeout_seconds=1, ffmpeg=str(slow_ffmpeg))


def test_c6_ffmpeg_reads_the_path_as_a_local_file_never_as_an_option_or_address(
    tmp_path: Path,
) -> None:
    recording_ffmpeg = tmp_path / "recording-ffmpeg"
    arguments_file = tmp_path / "arguments"
    recording_ffmpeg.write_text(
        f"#!{sys.executable}\nimport sys\nopen({str(arguments_file)!r}, 'w').write('\\n'.join(sys.argv[1:]))\n"
    )
    recording_ffmpeg.chmod(0o700)

    decode_audio(Path("-i"), timeout_seconds=5, ffmpeg=str(recording_ffmpeg))

    arguments = arguments_file.read_text().splitlines()
    assert arguments[arguments.index("-protocol_whitelist") + 1] == "file"
    assert arguments[arguments.index("-i") + 1] == f"file:{Path('-i').resolve()}"
