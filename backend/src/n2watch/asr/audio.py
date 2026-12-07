"""Decode an audio file into the samples the speech models take, through FFmpeg (spec §19.3).

FFmpeg runs as a process with an argument list, never through a shell, and
reads only the local file it is given.
"""

import subprocess
import sys
from array import array
from pathlib import Path

from n2watch.asr.speech_models import Samples, TranscriptionError
from n2watch.transcription.chunking import SAMPLE_RATE


def decode_audio(path: Path, *, timeout_seconds: int, ffmpeg: str = "ffmpeg") -> Samples:
    """Decode the file into 16 kHz mono float32 samples.

    The whole recording is held in memory: about 230 MB an hour.

    Raises:
        TranscriptionError: FFmpeg is missing, cannot read the file, or runs out of time.
    """
    command = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        # Local files only, and "file:" keeps a path from being read as an option
        # or another protocol.
        "-protocol_whitelist",
        "file",
        "-i",
        f"file:{path.resolve()}",
        "-vn",
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE),
        "-",
    ]
    try:
        result = subprocess.run(command, capture_output=True, timeout=timeout_seconds, check=False)
    except FileNotFoundError:
        raise TranscriptionError(
            "ffmpeg is not installed, so the audio cannot be decoded"
        ) from None
    except subprocess.TimeoutExpired:
        raise TranscriptionError(f"ffmpeg ran longer than {timeout_seconds} s") from None
    if result.returncode != 0:
        last_line = result.stderr.decode(errors="replace").strip().splitlines()[-1:] or [
            "no message"
        ]
        # FFmpeg may name the file; the message is stored and logged, so it says "input" instead.
        message = last_line[0].replace(f"file:{path.resolve()}", "input")
        raise TranscriptionError(f"ffmpeg could not decode the audio: {message}")

    samples = array("f")
    samples.frombytes(result.stdout)
    if sys.byteorder == "big":
        samples.byteswap()  # FFmpeg wrote little-endian floats
    return samples
