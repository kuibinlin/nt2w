"""WI-015 C10: the worker process runs the stages it has work for, and leaves `process_video` to the transcription worker."""

from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from n2watch.core.settings import JobSettings
from n2watch.discovery.feed import YouTubeFeed
from n2watch.discovery.history import YtDlpHistory
from n2watch.jobs.tables import JobStage
from n2watch.worker_main import upload_sources, work_by_stage

SETTINGS = JobSettings(
    database_url=SecretStr("postgresql+psycopg://unused@localhost/unused"),
    redis_url=SecretStr("redis://unused.invalid:6379/0"),
)


def test_c10_the_worker_runs_noop_and_discovery_jobs_and_no_processing_yet() -> None:
    stages = work_by_stage(async_sessionmaker(), SETTINGS)

    assert set(stages) == {JobStage.NOOP, JobStage.DISCOVERY}


def test_wi022_a_worker_with_the_notification_key_also_sends_deliveries() -> None:
    with_key = SETTINGS.model_copy(
        update={"notification_key": SecretStr(Fernet.generate_key().decode())}
    )

    stages = work_by_stage(async_sessionmaker(), with_key)

    assert set(stages) == {JobStage.NOOP, JobStage.DISCOVERY, JobStage.DELIVERY}


def test_c4_discovery_asks_the_feed_first_then_yt_dlp() -> None:
    sources = upload_sources(SETTINGS)

    assert [type(source) for source in sources] == [YouTubeFeed, YtDlpHistory]
