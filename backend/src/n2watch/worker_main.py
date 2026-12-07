"""The worker process: the work each job stage does. Run as `python -m n2watch.worker_main`.

`jobs/worker.py` claims, leases and completes jobs; this module says what
each stage's work is, which is the one place a stage is registered. A job of
a stage listed nowhere here stays queued for a worker that runs it, so
`process_video` jobs wait for the transcription worker (WI-014, M3 slice 7).
Deliveries are sent only by a worker given the notification key, which reads
destinations' credentials (spec §17.7).
"""

from functools import partial

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import n2watch.all_tables  # noqa: F401 -- the whole schema, so that every foreign key resolves
from n2watch.channels.sync_job import run_sync
from n2watch.core.settings import JobSettings
from n2watch.discovery.feed import YouTubeFeed
from n2watch.discovery.history import YtDlpHistory
from n2watch.discovery.sources import UploadSource
from n2watch.jobs import worker
from n2watch.jobs.tables import JobStage
from n2watch.jobs.worker import Work, WorkByStage, do_nothing
from n2watch.notifications.credentials import CredentialCipher
from n2watch.notifications.deliveries import deliver


def work_by_stage(sessions: async_sessionmaker[AsyncSession], settings: JobSettings) -> WorkByStage:
    stages: dict[str, Work] = {
        JobStage.NOOP: do_nothing,
        JobStage.DISCOVERY: partial(run_sync, sessions, settings, upload_sources(settings)),
    }
    if settings.notification_key is not None:
        cipher = CredentialCipher(settings.notification_key)
        stages[JobStage.DELIVERY] = partial(deliver, sessions, settings, cipher)
    return stages


def upload_sources(settings: JobSettings) -> list[UploadSource]:
    """Where discovery looks, in the order it asks: the RSS feed, then yt-dlp (FR-06)."""
    return [
        YouTubeFeed(timeout_seconds=settings.discovery_timeout_seconds),
        YtDlpHistory(
            timeout_seconds=settings.discovery_timeout_seconds,
            max_videos_per_tab=settings.discovery_history_max_videos,
            include_shorts=settings.discovery_include_shorts,
        ),
    ]


if __name__ == "__main__":
    worker.main(work_by_stage)
