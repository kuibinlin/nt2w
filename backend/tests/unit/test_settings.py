"""WI-001 C7: the API refuses to start without a usable database address."""

import pytest

from n2watch.core.settings import SettingsError, load_settings

VARIABLE = "N2WATCH_DATABASE_URL"


def test_missing_database_address_names_the_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(VARIABLE, raising=False)

    with pytest.raises(SettingsError, match=VARIABLE):
        load_settings()


@pytest.mark.parametrize(
    "address",
    [
        "postgresql://n2watch:do-not-print-me@postgres:5432/n2watch",
        "mysql+pymysql://n2watch:do-not-print-me@postgres/n2watch",
        "do-not-print-me",
        # An unencoded @ and : in the password: SQLAlchemy fails on the "port".
        "postgresql+psycopg://n2watch:do@not:print-me@postgres:5432/n2watch",
        "postgresql+psycopg://n2watch:do-not-print-me",
    ],
)
def test_malformed_database_address_is_rejected_without_repeating_it(
    monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    monkeypatch.setenv(VARIABLE, address)

    with pytest.raises(SettingsError, match=VARIABLE) as raised:
        load_settings()

    assert "do-not-print-me" not in str(raised.value)


def test_psycopg_database_address_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    address = "postgresql+psycopg://n2watch@postgres:5432/n2watch"
    monkeypatch.setenv(VARIABLE, address)

    settings = load_settings()

    assert settings.database_url.get_secret_value() == address


@pytest.mark.parametrize(
    ("variable", "value"),
    [("N2WATCH_LOG_LEVEL", "LOUD"), ("N2WATCH_LOG_FORMAT", "xml")],
)
def test_invalid_log_setting_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    """WI-002 C6."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://n2watch@postgres:5432/n2watch")
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable):
        load_settings()
