"""What the dispatcher and worker processes share: stopping on a signal, and showing they are alive.

A process that is alive touches a file in /tmp; Docker's health check runs
`python -m n2watch.jobs.lifecycle`, which passes while the file is recent. One
such process runs per container, so the path is fixed.
"""

import asyncio
import signal
import sys
import time
from pathlib import Path

LIVENESS_FILE = Path("/tmp/n2watch-alive")
ALIVE_EVERY_SECONDS = 10
STALE_AFTER_SECONDS = 60


def stop_on_signals() -> asyncio.Event:
    """An event set when the process receives SIGTERM (docker stop) or SIGINT (Ctrl-C)."""
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signal_number in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signal_number, stop.set)
    return stop


def mark_alive() -> None:
    LIVENESS_FILE.touch()


def is_alive() -> bool:
    try:
        age_seconds = time.time() - LIVENESS_FILE.stat().st_mtime
    except FileNotFoundError:
        return False
    return age_seconds < STALE_AFTER_SECONDS


if __name__ == "__main__":
    sys.exit(0 if is_alive() else 1)
