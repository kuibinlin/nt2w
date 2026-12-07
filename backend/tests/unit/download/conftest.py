"""Synthetic audio for the download tests, and the mark for tests that run the real FFmpeg."""

import math
import shutil
import struct
import wave
from pathlib import Path

import pytest

needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None, reason="FFmpeg is not installed on this machine"
)


def write_tone(
    path: Path, *, sample_rate_hz: int = 44_100, channels: int = 2, seconds: float = 0.5
) -> None:
    """A 440 Hz tone as a 16-bit PCM WAV, standing in for a downloaded file."""
    frame_count = int(sample_rate_hz * seconds)
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(channels)
        audio.setsampwidth(2)
        audio.setframerate(sample_rate_hz)
        for index in range(frame_count):
            sample = int(10_000 * math.sin(2 * math.pi * 440 * index / sample_rate_hz))
            audio.writeframes(struct.pack("<h", sample) * channels)
