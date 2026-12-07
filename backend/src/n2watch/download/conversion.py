"""Converting downloaded audio to what the recogniser takes: 16 kHz mono WAV, through FFmpeg.

FFmpeg runs as a process with an argument list, never through a shell
(spec section 19.3). Its inputs are paths the stage made itself.
"""

import subprocess
from pathlib import Path

from n2watch.download.failures import DownloadFailed, FailureReason

SAMPLE_RATE_HZ = 16_000


def convert_for_recognition(
    source: Path, target: Path, *, timeout_seconds: int, ffmpeg: str = "ffmpeg"
) -> None:
    """Write `source`'s audio to `target` as 16 kHz mono 16-bit PCM WAV.

    Raises:
        DownloadFailed: retryable, when FFmpeg is missing, fails or runs out of time;
            the download may have been cut short, and a new attempt downloads again.
    """
    command = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        # Read local files only: a downloaded file that is really a playlist
        # must not make FFmpeg fetch addresses written inside it.
        "-protocol_whitelist",
        "file",
        # "file:" keeps a path from being read as an option or another protocol.
        "-i",
        f"file:{source.resolve()}",
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE_HZ),
        "-c:a",
        "pcm_s16le",
        "-f",
        "wav",
        "-y",
        f"file:{target.resolve()}",
    ]
    try:
        subprocess.run(command, capture_output=True, text=True, timeout=timeout_seconds, check=True)
    except FileNotFoundError:
        raise DownloadFailed(FailureReason.CONVERSION_FAILED, "ffmpeg is not installed") from None
    except subprocess.TimeoutExpired:
        raise DownloadFailed(
            FailureReason.CONVERSION_FAILED, f"ffmpeg ran longer than {timeout_seconds} s"
        ) from None
    except subprocess.CalledProcessError as error:
        last_line = (error.stderr or "").strip().splitlines()[-1:] or ["no message"]
        raise DownloadFailed(
            FailureReason.CONVERSION_FAILED, f"ffmpeg exited {error.returncode}: {last_line[0]}"
        ) from None
