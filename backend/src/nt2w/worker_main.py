"""The worker processes: the one place where each job stage is given its work.

Run as `python -m nt2w.worker_main ROLE`, where ROLE is
  general        discovery, no-op, summary and delivery jobs (compose service `worker`);
  transcription  `process_video` jobs, which download and transcribe (compose
                 service `transcription-worker`, in the asr/ environment).

`jobs/worker.py` claims, leases and completes jobs. Each stage has its own
stream and its own number of jobs at once (spec §17.3, ADR-0013), so a job
waits in its stage's stream until a process of the right role runs. A process
checks at start-up that it can do its stages' work, and refuses to start,
naming what is missing, rather than fail every job later. Only a worker given
the notification key sends deliveries, since the key decrypts destinations'
credentials (spec §17.7); the transcription worker, which handles downloaded
media, never has it.
"""

import asyncio
import shutil
import sys
from collections.abc import Sequence
from contextlib import suppress
from datetime import UTC, datetime
from enum import StrEnum
from functools import partial

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import nt2w.all_tables  # noqa: F401 -- the whole schema, so that every foreign key resolves
from nt2w.asr.transformers_models import missing_model_libraries, transformers_speech_models
from nt2w.channels.sync_job import run_sync
from nt2w.core.database import create_database_engine
from nt2w.core.logging import configure_logging
from nt2w.core.settings import ENVIRONMENT_PREFIX, JobSettings, load_job_settings
from nt2w.discovery.feed import YouTubeFeed
from nt2w.discovery.history import YtDlpHistory
from nt2w.discovery.sources import UploadSource
from nt2w.download.stage import remove_abandoned_job_folders
from nt2w.download.youtube import YtDlpAudioSource
from nt2w.jobs.lifecycle import stop_on_signals
from nt2w.jobs.tables import JobStage
from nt2w.jobs.worker import StageWorker, do_nothing, serve_stages
from nt2w.notifications.credentials import CredentialCipher
from nt2w.notifications.deliveries import deliver
from nt2w.pipeline.rediscovery import queue_what_is_missing
from nt2w.pipeline.summary_stage import summary_work
from nt2w.pipeline.transcription_stage import transcription_work, youtube_audio
from nt2w.summaries.service import chat_model_from_settings

# How often the transcription worker removes job folders a killed worker left behind (FR-07).
SWEEP_EVERY_SECONDS = 3600

logger = structlog.stdlib.get_logger(__name__)


class WorkerRole(StrEnum):
    GENERAL = "general"
    TRANSCRIPTION = "transcription"


class WorkerCannotStart(Exception):
    """The process lacks something its stages need; the message names each thing."""


def general_stages(
    sessions: async_sessionmaker[AsyncSession], settings: JobSettings
) -> list[StageWorker]:
    """The general worker's stages: no-op, discovery, and deliveries and summaries when configured.

    Deliveries need the notification key (spec §17.7). Summaries run unless the
    operator switches them off; while their model's server cannot be reached,
    they wait (ADR-0013, ADR-0028). A video discovery finds again gets what it lacks: its summary
    job, or its deliveries (`pipeline.rediscovery`, FR-08).
    """
    discover = partial(
        run_sync,
        sessions,
        settings,
        upload_sources(settings),
        on_video_saved=queue_what_is_missing,
    )
    stages = [StageWorker(JobStage.NOOP, do_nothing), StageWorker(JobStage.DISCOVERY, discover)]
    if settings.notification_key is not None:
        cipher = CredentialCipher(settings.notification_key)
        stages.append(StageWorker(JobStage.DELIVERY, partial(deliver, sessions, settings, cipher)))
    else:
        logger.warning("deliveries wait: NT2W_NOTIFICATION_KEY is not set")
    chat_model = chat_model_from_settings(settings)
    if chat_model is None:
        # The jobs wait, attempts untouched, until summaries are switched on and
        # the worker restarted (ADR-0013).
        logger.warning("summaries wait: NT2W_SUMMARY_MODEL is empty, which switches them off")
        return stages
    stages.append(
        StageWorker(
            JobStage.SUMMARISE_VIDEO,
            summary_work(sessions, chat_model),
            settings.summary_concurrent_jobs,
        )
    )
    return stages


def upload_sources(settings: JobSettings) -> list[UploadSource]:
    """Where discovery looks, in the order it asks: the RSS feed, then yt-dlp (FR-06)."""
    return [
        YouTubeFeed(timeout_seconds=settings.discovery_timeout_seconds),
        YtDlpHistory(
            timeout_seconds=settings.discovery_timeout_seconds,
            max_videos_per_tab=settings.discovery_history_max_videos,
            concurrent_walks=settings.discovery_history_concurrent_walks,
            include_shorts=settings.discovery_include_shorts,
        ),
    ]


def transcription_stages(
    sessions: async_sessionmaker[AsyncSession], settings: JobSettings
) -> list[StageWorker]:
    """`process_video` jobs, with the transformers speech models (ADR-0001) and yt-dlp.

    Raises:
        WorkerCannotStart: a model revision, a model library or FFmpeg is missing.
    """
    problems = transcription_problems(settings)
    if problems:
        raise WorkerCannotStart("; ".join(problems))
    source = YtDlpAudioSource(
        socket_timeout_seconds=settings.download_socket_timeout_seconds,
        download_timeout_seconds=settings.download_timeout_minutes * 60,
    )
    work = transcription_work(
        sessions, settings, transformers_speech_models(settings), youtube_audio(settings, source)
    )
    return [StageWorker(JobStage.PROCESS_VIDEO, work, settings.transcription_concurrent_jobs)]


def transcription_problems(settings: JobSettings) -> list[str]:
    """What the transcription worker lacks to do its work, one line each; empty when it lacks nothing."""
    problems = []
    if settings.transcription_model_revision is None:
        problems.append(
            f"{ENVIRONMENT_PREFIX}TRANSCRIPTION_MODEL_REVISION is not set, and "
            f"{settings.transcription_model} has no tested commit to use instead"
        )
    missing = missing_model_libraries()
    if missing:
        problems.append(
            f"{', '.join(missing)} not installed: run the worker in the asr/ environment"
        )
    if shutil.which("ffmpeg") is None:
        problems.append("ffmpeg is not installed")
    return problems


STAGES_OF_ROLE = {
    WorkerRole.GENERAL: general_stages,
    WorkerRole.TRANSCRIPTION: transcription_stages,
}


async def sweep_abandoned_job_folders(settings: JobSettings, stop: asyncio.Event) -> None:
    """Remove, every hour until `stop` is set, the job folders a killed worker left behind."""
    while not stop.is_set():
        try:
            removed = await asyncio.to_thread(
                remove_abandoned_job_folders, settings, datetime.now(UTC)
            )
        except OSError as error:
            logger.error("abandoned job folders not swept", error=str(error))
        else:
            if removed:
                logger.info("abandoned job folders removed", count=removed)
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), SWEEP_EVERY_SECONDS)


async def run_worker(role: WorkerRole, settings: JobSettings) -> None:
    """Run the role's stages until SIGTERM or SIGINT.

    Raises:
        WorkerCannotStart: from the role's start-up check.
    """
    engine = create_database_engine(settings)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        stages = STAGES_OF_ROLE[role](sessions, settings)
        stop = stop_on_signals()
        logger.info("worker started", role=role, stages=[stage.stage for stage in stages])
        serving = serve_stages(settings, sessions, stages, stop)
        if role == WorkerRole.TRANSCRIPTION:
            await asyncio.gather(serving, sweep_abandoned_job_folders(settings, stop))
        else:
            await serving
        logger.info("worker stopped", role=role)
    finally:
        await engine.dispose()


def main(arguments: Sequence[str]) -> None:
    if len(arguments) != 1 or arguments[0] not in set(WorkerRole):
        raise SystemExit(f"Usage: python -m nt2w.worker_main {' or '.join(WorkerRole)}")
    role = WorkerRole(arguments[0])
    settings = load_job_settings()
    configure_logging(settings)
    try:
        asyncio.run(run_worker(role, settings))
    except WorkerCannotStart as error:
        logger.error("worker cannot start", role=role, problems=str(error))
        raise SystemExit(f"The {role} worker cannot start: {error}") from None


if __name__ == "__main__":
    main(sys.argv[1:])
