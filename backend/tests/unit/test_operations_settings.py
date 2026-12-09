"""WI-026 C14: the metrics token and the alert thresholds are typed, bounded and named when wrong."""

from pathlib import Path

import pytest

from nt2w.core.settings import SettingsError, load_settings

DATABASE_URL = "postgresql+psycopg://nt2w@postgres:5432/nt2w"
TOKEN_SEEN_ONLY_HERE = "metrics-token-that-must-not-be-printed"  # 38 characters


@pytest.fixture(autouse=True)
def database_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NT2W_DATABASE_URL", DATABASE_URL)


def test_c14_by_default_no_token_reads_the_metrics_and_the_thresholds_are_set() -> None:
    settings = load_settings()

    assert settings.metrics_token is None
    assert settings.alert_check_seconds == 60
    assert settings.alert_repeat_hours == 24
    assert settings.alert_clear_minutes == 15
    assert settings.alert_disk_path == Path("/")
    assert settings.alert_disk_free_percent == 10
    assert settings.alert_scheduler_stale_minutes == 10
    assert settings.alert_queue_wait_minutes == 240
    assert (settings.alert_failures, settings.alert_failure_window_minutes) == (5, 60)
    assert settings.alert_backup_max_age_hours == 26


def test_c14_an_empty_token_is_no_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Compose passes a variable that .env leaves empty as an empty string."""
    monkeypatch.setenv("NT2W_METRICS_TOKEN", "")

    assert load_settings().metrics_token is None


def test_c14_a_long_token_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NT2W_METRICS_TOKEN", TOKEN_SEEN_ONLY_HERE)

    token = load_settings().metrics_token

    assert token is not None and token.get_secret_value() == TOKEN_SEEN_ONLY_HERE


def test_c14_a_short_token_is_refused_without_repeating_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NT2W_METRICS_TOKEN", "short-secret-value")

    with pytest.raises(SettingsError, match="NT2W_METRICS_TOKEN") as raised:
        load_settings()

    assert "short-secret-value" not in str(raised.value)


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("NT2W_ALERT_CHECK_SECONDS", "1"),
        ("NT2W_ALERT_REPEAT_HOURS", "0"),
        ("NT2W_ALERT_CLEAR_MINUTES", "0"),
        ("NT2W_ALERT_DISK_FREE_PERCENT", "0"),
        ("NT2W_ALERT_DISK_FREE_PERCENT", "95"),
        ("NT2W_ALERT_SCHEDULER_STALE_MINUTES", "1"),
        ("NT2W_ALERT_QUEUE_WAIT_MINUTES", "a while"),
        ("NT2W_ALERT_FAILURES", "0"),
        ("NT2W_ALERT_FAILURE_WINDOW_MINUTES", "2"),
        ("NT2W_ALERT_BACKUP_MAX_AGE_HOURS", "1"),
    ],
)
def test_c14_an_out_of_bounds_threshold_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable):
        load_settings()


def test_c14_a_scheduler_is_not_stale_before_it_could_have_missed_two_ticks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NT2W_SCHEDULER_TICK_SECONDS", "300")
    monkeypatch.setenv("NT2W_ALERT_SCHEDULER_STALE_MINUTES", "9")

    with pytest.raises(SettingsError, match="NT2W_ALERT_SCHEDULER_STALE_MINUTES"):
        load_settings()
