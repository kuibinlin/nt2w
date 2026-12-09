"""WI-008 C6: the dispatcher and worker need a Redis address and bounded job timings (OD-11)."""

import pytest

from nt2w.core.settings import SettingsError, load_job_settings, load_settings

DATABASE_ADDRESS = "postgresql+psycopg://nt2w@postgres:5432/nt2w"
REDIS_ADDRESS = "redis://:do-not-print-me@redis:6379/0"


@pytest.fixture(autouse=True)
def _job_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NT2W_DATABASE_URL", DATABASE_ADDRESS)
    monkeypatch.setenv("NT2W_REDIS_URL", REDIS_ADDRESS)


def test_defaults_are_the_numbers_recorded_in_the_adr() -> None:
    settings = load_job_settings()

    assert settings.job_lease_seconds == 120
    assert settings.job_heartbeat_seconds == 10
    assert settings.job_max_attempts == 5
    assert settings.job_retry_base_seconds == 60
    assert settings.job_retry_max_seconds == 3600
    assert settings.job_redelivery_seconds == 900


def test_a_worker_lists_two_channels_through_yt_dlp_at_once_unless_told_otherwise() -> None:
    """Two walks fit the worker's memory ceiling in `compose.yaml` (ADR-0005's amendment)."""
    assert load_job_settings().discovery_history_concurrent_walks == 2


def test_missing_redis_address_names_the_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NT2W_REDIS_URL")

    with pytest.raises(SettingsError, match="NT2W_REDIS_URL"):
        load_job_settings()


@pytest.mark.parametrize(
    "address",
    ["http://:do-not-print-me@redis:6379/0", "do-not-print-me", "postgresql://redis/0"],
)
def test_an_address_that_is_not_redis_is_rejected_without_repeating_it(
    monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    monkeypatch.setenv("NT2W_REDIS_URL", address)

    with pytest.raises(SettingsError, match="NT2W_REDIS_URL") as raised:
        load_job_settings()

    assert "do-not-print-me" not in str(raised.value)


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("NT2W_JOB_LEASE_SECONDS", "5"),
        ("NT2W_JOB_LEASE_SECONDS", "100000"),
        ("NT2W_JOB_HEARTBEAT_SECONDS", "0"),
        ("NT2W_JOB_MAX_ATTEMPTS", "0"),
        ("NT2W_JOB_MAX_ATTEMPTS", "1000"),
        ("NT2W_JOB_RETRY_BASE_SECONDS", "0"),
        ("NT2W_JOB_RETRY_MAX_SECONDS", "1000000"),
        ("NT2W_JOB_REDELIVERY_SECONDS", "10"),
        ("NT2W_DISCOVERY_HISTORY_CONCURRENT_WALKS", "0"),
        ("NT2W_DISCOVERY_HISTORY_CONCURRENT_WALKS", "11"),
        ("NT2W_JOB_LEASE_SECONDS", "two minutes"),
    ],
)
def test_a_value_out_of_bounds_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable):
        load_job_settings()


def test_a_heartbeat_that_could_miss_the_lease_names_the_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Three heartbeats must fit in one lease, so that one slow beat does not lose it.
    monkeypatch.setenv("NT2W_JOB_LEASE_SECONDS", "60")
    monkeypatch.setenv("NT2W_JOB_HEARTBEAT_SECONDS", "21")

    with pytest.raises(SettingsError, match="NT2W_JOB_HEARTBEAT_SECONDS"):
        load_job_settings()


def test_a_longest_retry_delay_shorter_than_the_first_names_the_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NT2W_JOB_RETRY_BASE_SECONDS", "600")
    monkeypatch.setenv("NT2W_JOB_RETRY_MAX_SECONDS", "300")

    with pytest.raises(SettingsError, match="NT2W_JOB_RETRY_MAX_SECONDS"):
        load_job_settings()


def test_the_shared_settings_do_not_need_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    """The scheduler, the migration and create_admin need no Redis.

    The API does since WI-029, for its per-client limits; it refuses to start
    without it (`tests/unit/test_client_limits.py`).
    """
    monkeypatch.delenv("NT2W_REDIS_URL")

    settings = load_settings()

    assert settings.redis_url is None


def test_wi011_download_defaults() -> None:
    settings = load_job_settings()

    assert settings.download_max_duration_minutes == 120
    assert settings.download_timeout_minutes == 30
    assert settings.download_abandoned_folder_hours == 24


def test_wi011_an_abandoned_folder_age_a_running_job_could_reach_names_the_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A running job's folder looks idle while it transcribes; the sweep must not take it."""
    monkeypatch.setenv("NT2W_DOWNLOAD_MAX_DURATION_MINUTES", "240")
    monkeypatch.setenv("NT2W_DOWNLOAD_ABANDONED_FOLDER_HOURS", "15")

    with pytest.raises(SettingsError, match="DOWNLOAD_ABANDONED_FOLDER_HOURS must be at least"):
        load_job_settings()


def test_wi022_notifications_link_to_youtube_only_and_skip_history_unless_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Compose passes an unset address as an empty string.
    monkeypatch.setenv("NT2W_PUBLIC_URL", "")

    settings = load_job_settings()

    assert settings.public_url is None
    assert (settings.notify_initial_sync, settings.notify_historical) == (True, False)


def test_wi022_the_public_address_is_read_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NT2W_PUBLIC_URL", "https://nt2w.example.org")

    assert str(load_job_settings().public_url) == "https://nt2w.example.org/"


@pytest.mark.parametrize(
    "address",
    [
        "ftp://nt2w.example.org",
        "https://user:secret@nt2w.example.org",
        "https://nt2w.example.org/?next=elsewhere",
        "https://nt2w.example.org/#part",
        "https://nt2w.example.org/" + "a" * 300,
        "not an address",
    ],
)
def test_wi022_a_public_address_that_is_not_a_plain_web_address_is_refused(
    monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    monkeypatch.setenv("NT2W_PUBLIC_URL", address)

    with pytest.raises(SettingsError, match="NT2W_PUBLIC_URL"):
        load_job_settings()
