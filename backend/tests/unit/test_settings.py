"""WI-001 C7: the API refuses to start without a usable database address."""

import pytest

from nt2w.core.settings import SettingsError, load_settings

VARIABLE = "NT2W_DATABASE_URL"


def test_missing_database_address_names_the_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(VARIABLE, raising=False)

    with pytest.raises(SettingsError, match=VARIABLE):
        load_settings()


@pytest.mark.parametrize(
    "address",
    [
        "postgresql://nt2w:do-not-print-me@postgres:5432/nt2w",
        "mysql+pymysql://nt2w:do-not-print-me@postgres/nt2w",
        "do-not-print-me",
        # An unencoded @ and : in the password: SQLAlchemy fails on the "port".
        "postgresql+psycopg://nt2w:do@not:print-me@postgres:5432/nt2w",
        "postgresql+psycopg://nt2w:do-not-print-me",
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
    address = "postgresql+psycopg://nt2w@postgres:5432/nt2w"
    monkeypatch.setenv(VARIABLE, address)

    settings = load_settings()

    assert settings.database_url.get_secret_value() == address


@pytest.mark.parametrize(
    ("variable", "value"),
    [("NT2W_LOG_LEVEL", "LOUD"), ("NT2W_LOG_FORMAT", "xml")],
)
def test_invalid_log_setting_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    """WI-002 C6."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://nt2w@postgres:5432/nt2w")
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable):
        load_settings()


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("NT2W_PASSWORD_HASH_TIME_COST", "1"),
        ("NT2W_PASSWORD_HASH_MEMORY_KIB", "1024"),
        ("NT2W_PASSWORD_HASH_PARALLELISM", "0"),
        ("NT2W_PASSWORD_HASH_CONCURRENCY", "17"),
        ("NT2W_SESSION_LIFETIME_DAYS", "0"),
        ("NT2W_SESSION_COOKIE_SECURE", "maybe"),
        ("NT2W_LOGIN_FAILURE_LIMIT", "0"),
        ("NT2W_LOGIN_FAILURE_WINDOW_MINUTES", "-5"),
    ],
)
def test_out_of_bounds_account_setting_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    """WI-006 C11."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://nt2w@postgres:5432/nt2w")
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable):
        load_settings()


def test_hashing_that_could_exceed_its_memory_budget_names_both_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent hashes must fit in the API container's memory (WI-006)."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://nt2w@postgres:5432/nt2w")
    monkeypatch.setenv("NT2W_PASSWORD_HASH_MEMORY_KIB", "262144")
    monkeypatch.setenv("NT2W_PASSWORD_HASH_CONCURRENCY", "2")

    with pytest.raises(SettingsError) as refused:
        load_settings()

    assert "NT2W_PASSWORD_HASH_MEMORY_KIB" in str(refused.value)
    assert "NT2W_PASSWORD_HASH_CONCURRENCY" in str(refused.value)


def test_summary_settings_default_to_a_local_server_and_the_chosen_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WI-012 C7: the default model is qwen3:4b-instruct; the operator may set another (ADR-0027, ADR-0028)."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://nt2w@postgres:5432/nt2w")

    settings = load_settings()

    assert str(settings.summary_base_url) == "http://ollama:11434/v1"
    assert settings.summary_model == "qwen3:4b-instruct"
    assert settings.summary_context_tokens == 8192
    assert settings.summary_timeout_seconds == 600


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("NT2W_SUMMARY_BASE_URL", "ollama:11434"),
        ("NT2W_SUMMARY_BASE_URL", "file:///etc/passwd"),
        ("NT2W_SUMMARY_CONTEXT_TOKENS", "8191"),
        ("NT2W_SUMMARY_TIMEOUT_SECONDS", "0"),
    ],
)
def test_invalid_summary_setting_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    """WI-012 C7."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://nt2w@postgres:5432/nt2w")
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable):
        load_settings()


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("NT2W_NOTIFICATION_KEY", "do-not-print-me"),
        # Base64 of the value above, so not 32 bytes. Not a secret: gitleaks:allow on its line.
        ("NT2W_NOTIFICATION_KEY", "ZG8tbm90LXByaW50LW1l"),  # gitleaks:allow
        ("NT2W_NOTIFICATION_KEY", "dö-not-print-me"),
        ("NT2W_NOTIFICATION_TIMEOUT_SECONDS", "0"),
        ("NT2W_NOTIFICATION_TESTS_PER_HOUR", "0"),
    ],
)
def test_invalid_notification_setting_names_the_variable_without_repeating_it(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    """WI-016: a key that is not a Fernet key stops start-up, and is not quoted."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://nt2w@postgres:5432/nt2w")
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable) as raised:
        load_settings()

    assert value not in str(raised.value)


def test_notifications_wait_for_a_key_and_accept_a_fernet_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WI-016: without a key no destination can be saved; a 32-byte URL-safe base64 key is accepted."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://nt2w@postgres:5432/nt2w")
    assert load_settings().notification_key is None

    key = "A" * 43 + "="
    monkeypatch.setenv("NT2W_NOTIFICATION_KEY", key)
    notification_key = load_settings().notification_key

    assert notification_key is not None
    assert notification_key.get_secret_value() == key


def test_an_empty_summary_model_switches_summaries_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-0028: summaries are on by default; `NT2W_SUMMARY_MODEL=` in .env switches them off."""
    monkeypatch.setenv(VARIABLE, "postgresql+psycopg://nt2w@postgres:5432/nt2w")
    monkeypatch.setenv("NT2W_SUMMARY_MODEL", "")

    assert load_settings().summary_model is None
