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


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("N2WATCH_PASSWORD_HASH_TIME_COST", "1"),
        ("N2WATCH_PASSWORD_HASH_MEMORY_KIB", "1024"),
        ("N2WATCH_PASSWORD_HASH_PARALLELISM", "0"),
        ("N2WATCH_PASSWORD_HASH_CONCURRENCY", "17"),
        ("N2WATCH_SESSION_LIFETIME_DAYS", "0"),
        ("N2WATCH_SESSION_COOKIE_SECURE", "maybe"),
        ("N2WATCH_LOGIN_FAILURE_LIMIT", "0"),
        ("N2WATCH_LOGIN_FAILURE_WINDOW_MINUTES", "-5"),
    ],
)
def test_out_of_bounds_account_setting_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    """WI-006 C11."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://n2watch@postgres:5432/n2watch")
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable):
        load_settings()


def test_hashing_that_could_exceed_its_memory_budget_names_both_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WI-006, security review: concurrent hashes must fit in the API container."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://n2watch@postgres:5432/n2watch")
    monkeypatch.setenv("N2WATCH_PASSWORD_HASH_MEMORY_KIB", "262144")
    monkeypatch.setenv("N2WATCH_PASSWORD_HASH_CONCURRENCY", "2")

    with pytest.raises(SettingsError) as refused:
        load_settings()

    assert "N2WATCH_PASSWORD_HASH_MEMORY_KIB" in str(refused.value)
    assert "N2WATCH_PASSWORD_HASH_CONCURRENCY" in str(refused.value)


def test_summary_settings_default_to_a_local_server_and_no_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WI-012 C7: no model is chosen until it is measured (OD-12, ADR-0006)."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://n2watch@postgres:5432/n2watch")

    settings = load_settings()

    assert str(settings.summary_base_url) == "http://ollama:11434/v1"
    assert settings.summary_model is None
    assert settings.summary_context_tokens == 8192
    assert settings.summary_timeout_seconds == 600


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("N2WATCH_SUMMARY_BASE_URL", "ollama:11434"),
        ("N2WATCH_SUMMARY_BASE_URL", "file:///etc/passwd"),
        ("N2WATCH_SUMMARY_MODEL", ""),
        ("N2WATCH_SUMMARY_CONTEXT_TOKENS", "8191"),
        ("N2WATCH_SUMMARY_TIMEOUT_SECONDS", "0"),
    ],
)
def test_invalid_summary_setting_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    """WI-012 C7."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://n2watch@postgres:5432/n2watch")
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable):
        load_settings()


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("N2WATCH_NOTIFICATION_KEY", "do-not-print-me"),
        ("N2WATCH_NOTIFICATION_KEY", "ZG8tbm90LXByaW50LW1l"),  # base64, but not 32 bytes
        ("N2WATCH_NOTIFICATION_KEY", "dö-not-print-me"),
        ("N2WATCH_NOTIFICATION_TIMEOUT_SECONDS", "0"),
        ("N2WATCH_NOTIFICATION_TESTS_PER_HOUR", "0"),
    ],
)
def test_invalid_notification_setting_names_the_variable_without_repeating_it(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    """WI-016: a key that is not a Fernet key stops start-up, and is not quoted."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://n2watch@postgres:5432/n2watch")
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable) as raised:
        load_settings()

    assert value not in str(raised.value)


def test_notifications_wait_for_a_key_and_accept_a_fernet_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WI-016: without a key no destination can be saved; a 32-byte URL-safe base64 key is accepted."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://n2watch@postgres:5432/n2watch")
    assert load_settings().notification_key is None

    key = "A" * 43 + "="
    monkeypatch.setenv("N2WATCH_NOTIFICATION_KEY", key)
    notification_key = load_settings().notification_key

    assert notification_key is not None
    assert notification_key.get_secret_value() == key
