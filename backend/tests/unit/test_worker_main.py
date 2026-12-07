"""The worker processes: which stages each role runs (WI-015 C10, WI-017 C6), and what stops a transcription worker from starting."""

import shutil
from functools import partial

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from n2watch.core.settings import JobSettings
from n2watch.discovery.feed import YouTubeFeed
from n2watch.discovery.history import YtDlpHistory
from n2watch.jobs.tables import JobStage
from n2watch.pipeline.rediscovery import queue_what_is_missing
from n2watch.worker_main import (
    WorkerCannotStart,
    general_stages,
    transcription_problems,
    transcription_stages,
    upload_sources,
)

SETTINGS = JobSettings(
    database_url=SecretStr("postgresql+psycopg://unused@localhost/unused"),
    redis_url=SecretStr("redis://unused.invalid:6379/0"),
)
REVISION = "0123456789abcdef0123456789abcdef01234567"


def test_c10_the_general_worker_runs_noop_and_discovery_and_no_processing() -> None:
    stages = general_stages(async_sessionmaker(), SETTINGS)

    assert [stage.stage for stage in stages] == [JobStage.NOOP, JobStage.DISCOVERY]


def test_wi017_c6_with_a_summary_model_the_general_worker_runs_summaries_one_at_a_time() -> None:
    settings = SETTINGS.model_copy(update={"summary_model": "some-model:8b"})

    stages = general_stages(async_sessionmaker(), settings)

    [summaries] = [stage for stage in stages if stage.stage == JobStage.SUMMARISE_VIDEO]
    assert summaries.concurrent_jobs == 1
    assert JobStage.PROCESS_VIDEO not in [stage.stage for stage in stages]


def test_wi022_a_worker_with_the_notification_key_also_sends_deliveries() -> None:
    with_key = SETTINGS.model_copy(
        update={"notification_key": SecretStr(Fernet.generate_key().decode())}
    )

    stages = general_stages(async_sessionmaker(), with_key)

    assert [stage.stage for stage in stages] == [
        JobStage.NOOP,
        JobStage.DISCOVERY,
        JobStage.DELIVERY,
    ]


def test_wi017_a_video_discovery_finds_again_gets_the_deliveries_it_lacks() -> None:
    """FR-08 rows 3 and 4: discovery hands each saved video to the pipeline's `queue_what_is_missing`."""
    [discovery] = [
        stage
        for stage in general_stages(async_sessionmaker(), SETTINGS)
        if stage.stage == JobStage.DISCOVERY
    ]

    assert isinstance(discovery.work, partial)
    assert discovery.work.keywords["on_video_saved"] is queue_what_is_missing


def test_c4_discovery_asks_the_feed_first_then_yt_dlp() -> None:
    sources = upload_sources(SETTINGS)

    assert [type(source) for source in sources] == [YouTubeFeed, YtDlpHistory]


def test_wi017_c6_the_transcription_worker_names_everything_it_lacks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr("n2watch.worker_main.missing_model_libraries", lambda: ["torch"])

    problems = transcription_problems(SETTINGS)

    assert problems == [
        "N2WATCH_TRANSCRIPTION_MODEL_REVISION is not set",
        "N2WATCH_TRANSCRIPTION_ALIGNER_REVISION is not set",
        "torch not installed: run the worker in the asr/ environment",
        "ffmpeg is not installed",
    ]
    with pytest.raises(WorkerCannotStart, match="TRANSCRIPTION_MODEL_REVISION is not set"):
        transcription_stages(async_sessionmaker(), SETTINGS)


def test_wi017_c6_a_transcription_worker_with_everything_runs_process_video_one_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("n2watch.worker_main.missing_model_libraries", lambda: [])
    settings = SETTINGS.model_copy(
        update={
            "transcription_model_revision": REVISION,
            "transcription_aligner_revision": REVISION,
        }
    )

    [stage] = transcription_stages(async_sessionmaker(), settings)

    assert (stage.stage, stage.concurrent_jobs) == (JobStage.PROCESS_VIDEO, 1)
