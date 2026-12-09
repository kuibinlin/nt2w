"""WI-019 C11: the scheduling settings have the specification's defaults and refuse what makes no sense."""

from datetime import time

import pytest

from nt2w.core.settings import SettingsError, load_settings


@pytest.fixture(autouse=True)
def database_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NT2W_DATABASE_URL", "postgresql+psycopg://nt2w@postgres/nt2w")


def test_c11_the_defaults_are_the_specifications() -> None:
    settings = load_settings()

    assert settings.schedule_default_times == [time(8), time(12), time(20)]
    assert settings.schedule_min_interval_minutes == 5
    assert settings.scheduler_tick_seconds == 60


def test_c11_default_times_are_read_as_a_json_list_and_put_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NT2W_SCHEDULE_DEFAULT_TIMES", '["21:30", "07:00"]')

    assert load_settings().schedule_default_times == [time(7), time(21, 30)]


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("NT2W_SCHEDULE_DEFAULT_TIMES", "[]"),
        ("NT2W_SCHEDULE_DEFAULT_TIMES", '["08:00", "08:00"]'),
        ("NT2W_SCHEDULE_DEFAULT_TIMES", '["08:00:30"]'),
        ("NT2W_SCHEDULE_DEFAULT_TIMES", '["25:00"]'),
        ("NT2W_SCHEDULE_MIN_INTERVAL_MINUTES", "0"),
        ("NT2W_SCHEDULER_TICK_SECONDS", "1"),
        ("NT2W_SYNC_MAX_DAYS", "2"),
        ("NT2W_MANUAL_SYNCS_PER_HOUR", "0"),
    ],
)
def test_c11_a_value_out_of_bounds_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable):
        load_settings()
