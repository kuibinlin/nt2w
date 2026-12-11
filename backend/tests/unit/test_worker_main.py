"""The worker processes: which stages each role runs (WI-015 C10, WI-017 C6), and what stops a transcription worker from starting."""

import shutil
from functools import partial

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from nt2w.core.settings import JobSettings
from nt2w.discovery.feed import YouTubeFeed
from nt2w.discovery.history import YtDlpHistory
from nt2w.jobs.tables import JobStage
from nt2w.pipeline.rediscovery import queue_what_is_missing
from nt2w.worker_main import (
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


def test_c10_the_general_worker_runs_noop_discovery_and_summaries_and_no_processing() -> None:
    stages = general_stages(async_sessionmaker(), SETTINGS)

    assert [stage.stage for stage in stages] == [
        JobStage.NOOP,
        JobStage.DISCOVERY,
        JobStage.SUMMARISE_VIDEO,
    ]


def test_wi017_c6_the_general_worker_runs_summaries_one_at_a_time_with_the_default_model() -> None:
    """ADR-0028: summaries need no setting; their jobs wait while the model's server is away."""
    stages = general_stages(async_sessionmaker(), SETTINGS)

    [summaries] = [stage for stage in stages if stage.stage == JobStage.SUMMARISE_VIDEO]
    assert summaries.concurrent_jobs == 1


def test_wi017_c6_with_summaries_switched_off_the_general_worker_takes_no_summary_job() -> None:
    switched_off = JobSettings(
        database_url=SETTINGS.database_url, redis_url=SETTINGS.redis_url, summary_model=""
    )

    stages = general_stages(async_sessionmaker(), switched_off)

    assert [stage.stage for stage in stages] == [JobStage.NOOP, JobStage.DISCOVERY]


def test_wi022_a_worker_with_the_notification_key_also_sends_deliveries() -> None:
    with_key = SETTINGS.model_copy(
        update={"notification_key": SecretStr(Fernet.generate_key().decode())}
    )

    stages = general_stages(async_sessionmaker(), with_key)

    assert [stage.stage for stage in stages] == [
        JobStage.NOOP,
        JobStage.DISCOVERY,
        JobStage.DELIVERY,
        JobStage.SUMMARISE_VIDEO,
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
    monkeypatch.setattr("nt2w.worker_main.missing_model_libraries", lambda: ["torch"])

    # The 1.7B model has no tested commit to fall back on (ADR-0028).
    untested_model = JobSettings(
        database_url=SETTINGS.database_url,
        redis_url=SETTINGS.redis_url,
        transcription_model="Qwen/Qwen3-ASR-1.7B",
    )

    problems = transcription_problems(untested_model)

    assert problems == [
        "NT2W_TRANSCRIPTION_MODEL_REVISION is not set, and Qwen/Qwen3-ASR-1.7B has no "
        "tested commit to use instead",
        "torch not installed: run the worker in the asr/ environment",
        "ffmpeg is not installed",
    ]
    with pytest.raises(WorkerCannotStart, match="TRANSCRIPTION_MODEL_REVISION is not set"):
        transcription_stages(async_sessionmaker(), untested_model)


def test_wi017_c6_the_default_model_lacks_no_revision(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("nt2w.worker_main.missing_model_libraries", lambda: [])

    assert transcription_problems(SETTINGS) == []


def test_wi017_c6_a_transcription_worker_with_everything_runs_process_video_one_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("nt2w.worker_main.missing_model_libraries", lambda: [])
    settings = SETTINGS.model_copy(
        update={
            "transcription_model_revision": REVISION,
            "transcription_aligner_revision": REVISION,
        }
    )

    [stage] = transcription_stages(async_sessionmaker(), settings)

    assert (stage.stage, stage.concurrent_jobs) == (JobStage.PROCESS_VIDEO, 1)
