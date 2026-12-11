"""WI-029 C10, C11: per-client limits without Redis, and their settings."""

import asyncio
from datetime import timedelta

import pytest
from structlog.testing import capture_logs

from nt2w.core.client_limits import (
    REDIS_TIMEOUT_SECONDS,
    ClientLimit,
    ClientRequestCounter,
    LimitedRequest,
)
from nt2w.core.settings import SettingsError, load_settings
from nt2w.main import create_app_from_environment

# Port 1 on this machine has nothing listening: a connection is refused at once.
UNREACHABLE_REDIS = "redis://127.0.0.1:1/0"
DATABASE_ADDRESS = "postgresql+psycopg://nt2w@postgres:5432/nt2w"


@pytest.fixture(autouse=True)
def _database_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NT2W_DATABASE_URL", DATABASE_ADDRESS)


LIMIT = ClientLimit(requests=1, window=timedelta(minutes=1), refusal="Too many searches just now.")


async def test_c10_a_redis_that_cannot_be_reached_admits_the_request_and_says_so() -> None:
    counter = ClientRequestCounter.connect(UNREACHABLE_REDIS)

    with capture_logs() as logs:
        waits = [
            await counter.admit(LimitedRequest.SEARCH, "198.51.100.7", LIMIT) for _ in range(3)
        ]
    await counter.close()

    assert waits == [0, 0, 0]
    assert [log["event"] for log in logs] == [
        "request admitted uncounted: Redis could not be reached"
    ] * 3
    assert all(log["log_level"] == "warning" for log in logs)


async def test_c10_a_redis_that_does_not_answer_holds_the_request_up_once_and_briefly() -> None:
    async def never_answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read()  # until the counter gives up and closes the connection

    silent = await asyncio.start_server(never_answer, "127.0.0.1", 0)
    port = silent.sockets[0].getsockname()[1]
    counter = ClientRequestCounter.connect(f"redis://127.0.0.1:{port}/0")

    # One timeout of REDIS_TIMEOUT_SECONDS, not one per retry.
    async with asyncio.timeout(REDIS_TIMEOUT_SECONDS * 3):
        wait = await counter.admit(LimitedRequest.SEARCH, "198.51.100.7", LIMIT)
    await counter.close()
    silent.close()

    assert wait == 0


def test_c11_the_api_refuses_to_start_without_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NT2W_REDIS_URL", raising=False)

    with pytest.raises(SettingsError, match="NT2W_REDIS_URL"):
        create_app_from_environment()


@pytest.mark.parametrize(("hops", "warned"), [("0", True), ("1", False)])
def test_c11_the_api_says_at_start_when_it_cannot_tell_clients_apart(
    monkeypatch: pytest.MonkeyPatch, hops: str, warned: bool
) -> None:
    monkeypatch.setenv("NT2W_REDIS_URL", UNREACHABLE_REDIS)
    monkeypatch.setenv("NT2W_TRUSTED_PROXY_HOPS", hops)
    # No logging set-up: capture_logs then sees the lines, and other tests' logging is unchanged.
    monkeypatch.setattr("nt2w.main.configure_logging", lambda settings: None)

    with capture_logs() as logs:
        create_app_from_environment()

    warnings = [log["event"] for log in logs if log["log_level"] == "warning"]
    assert any("NT2W_TRUSTED_PROXY_HOPS is 0" in warning for warning in warnings) == warned


def test_c11_the_defaults_are_generous() -> None:
    settings = load_settings()

    assert settings.channels_per_user == 200
    assert settings.follows_per_hour == 20
    assert settings.trusted_proxy_hops == 0
    assert (settings.sign_in_client_limit, settings.sign_in_client_window_minutes) == (30, 15)
    assert (
        settings.registration_client_limit,
        settings.registration_client_window_minutes,
    ) == (5, 60)
    assert (settings.search_account_limit, settings.search_account_window_minutes) == (60, 1)


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("NT2W_CHANNELS_PER_USER", "0"),
        ("NT2W_TRUSTED_PROXY_HOPS", "-1"),
        ("NT2W_TRUSTED_PROXY_HOPS", "6"),
        ("NT2W_SIGN_IN_CLIENT_LIMIT", "0"),
        ("NT2W_SIGN_IN_CLIENT_WINDOW_MINUTES", "0"),
        ("NT2W_REGISTRATION_CLIENT_LIMIT", "0"),
        ("NT2W_REGISTRATION_CLIENT_WINDOW_MINUTES", "1441"),
        ("NT2W_SEARCH_ACCOUNT_LIMIT", "many"),
        ("NT2W_SEARCH_ACCOUNT_WINDOW_MINUTES", "0"),
        ("NT2W_REDIS_URL", "http://redis:6379/0"),
    ],
)
def test_c11_an_out_of_bounds_limit_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable):
        load_settings()
