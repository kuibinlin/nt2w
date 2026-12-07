"""WI-006: the first administrator, signing in and out, and who a session lets through.

These were written before the code they test (a risky work item). Each test
drives the real application against a migrated PostgreSQL database.
"""

import asyncio
import io
from collections.abc import Iterator
from http import HTTPStatus

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, insert, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.accounts import create_admin
from n2watch.accounts.passwords import PasswordHasher
from n2watch.accounts.service import (
    AccountDetailsInvalid,
    AccountTaken,
    AdministratorExists,
    create_first_administrator,
)
from n2watch.accounts.sessions import SESSION_COOKIE
from n2watch.accounts.tables import User, UserRole, UserStatus
from n2watch.core.database import create_database_engine
from n2watch.core.settings import Settings
from n2watch.main import create_app
from tests.conftest import CapturedLogs

PASSWORD = "correct horse battery staple"
FAILURE_LIMIT = 3


@pytest.fixture
def settings(migrated_database_url: str) -> Settings:
    # The cheapest hashing the bounds allow, so that the tests stay fast.
    return Settings(
        database_url=SecretStr(migrated_database_url),
        password_hash_time_cost=2,
        password_hash_memory_kib=19_456,
        password_hash_parallelism=1,
        login_failure_limit=FAILURE_LIMIT,
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    # https, so that the client keeps and sends the Secure cookie.
    with TestClient(create_app(settings), base_url="https://testserver") as test_client:
        yield test_client


def create_administrator(
    settings: Settings, username: str = "root", email: str = "root@example.org"
) -> None:
    async def create() -> None:
        engine = create_database_engine(settings)
        try:
            async with AsyncSession(engine) as session:
                await create_first_administrator(
                    session, PasswordHasher(settings), username, email, PASSWORD
                )
        finally:
            await engine.dispose()

    asyncio.run(create())


def add_user(settings: Settings, username: str, status: UserStatus) -> None:
    """A regular account in the given state (administration builds these in M1 slice 6)."""
    engine = create_engine(settings.database_url.get_secret_value())
    with engine.begin() as connection:
        connection.execute(
            insert(User).values(
                username=username,
                email=f"{username}@example.org",
                password_hash=asyncio.run(PasswordHasher(settings).hash(PASSWORD)),
                role=UserRole.USER,
                status=status,
            )
        )
    engine.dispose()


def run_sql(settings: Settings, statement: str) -> None:
    engine = create_engine(settings.database_url.get_secret_value())
    with engine.begin() as connection:
        connection.execute(text(statement))
    engine.dispose()


def set_status(settings: Settings, username: str, status: UserStatus) -> None:
    engine = create_engine(settings.database_url.get_secret_value())
    with engine.begin() as connection:
        connection.execute(update(User).where(User.username == username).values(status=status))
    engine.dispose()


def sign_in(
    client: TestClient, username: str = "root", password: str = PASSWORD
) -> httpx2.Response:
    return client.post("/auth/login", json={"username": username, "password": password})


def me_with(client: TestClient, token: str | None) -> httpx2.Response:
    """GET /me holding exactly this session token, whatever the client kept."""
    client.cookies.clear()
    headers = {"cookie": f"{SESSION_COOKIE}={token}"} if token else {}
    return client.get("/me", headers=headers)


def without_request_id(response: httpx2.Response) -> dict[str, object]:
    body: dict[str, object] = response.json()
    body.pop("request_id")
    return body


# C1: the first administrator


def test_the_first_administrator_is_active_with_an_argon2id_hash(settings: Settings) -> None:
    create_administrator(settings, username="Root")

    engine = create_engine(settings.database_url.get_secret_value())
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT username, role, status, password_hash FROM users")
        ).one()
    engine.dispose()
    assert (row.username, row.role, row.status) == ("root", "admin", "active")
    assert row.password_hash.startswith("$argon2id$")
    assert PASSWORD not in row.password_hash


def test_a_second_administrator_is_refused(settings: Settings) -> None:
    create_administrator(settings)

    with pytest.raises(AdministratorExists):
        create_administrator(settings, username="other", email="other@example.org")


@pytest.mark.parametrize(
    ("username", "email", "field"),
    [
        ("ab", "root@example.org", "username"),
        ("has space", "root@example.org", "username"),
        ("-leading", "root@example.org", "username"),
        ("x" * 33, "root@example.org", "username"),
        ("root", "not-an-address", "email"),
        ("root", "two@@example.org", "email"),
        ("root", "spaced @example.org", "email"),
    ],
)
def test_malformed_account_details_are_refused(
    settings: Settings, username: str, email: str, field: str
) -> None:
    with pytest.raises(AccountDetailsInvalid) as refused:
        create_administrator(settings, username=username, email=email)

    assert refused.value.field == field


def test_a_short_password_is_refused(settings: Settings) -> None:
    async def create() -> None:
        engine = create_database_engine(settings)
        try:
            async with AsyncSession(engine) as session:
                await create_first_administrator(
                    session, PasswordHasher(settings), "root", "root@example.org", "too-short"
                )
        finally:
            await engine.dispose()

    with pytest.raises(AccountDetailsInvalid) as refused:
        asyncio.run(create())

    assert refused.value.field == "password"


@pytest.mark.parametrize(
    ("username", "email", "field"),
    [("ALICE", "new@example.org", "username"), ("new", "Alice@Example.ORG", "email")],
)
def test_a_username_or_email_differing_only_in_case_is_taken(
    settings: Settings, username: str, email: str, field: str
) -> None:
    add_user(settings, "alice", UserStatus.ACTIVE)

    with pytest.raises(AccountTaken) as refused:
        create_administrator(settings, username=username, email=email)

    assert refused.value.field == field


def test_the_command_reads_the_password_from_standard_input_and_refuses_a_second_run(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("N2WATCH_DATABASE_URL", settings.database_url.get_secret_value())
    monkeypatch.setenv("N2WATCH_PASSWORD_HASH_TIME_COST", "2")
    monkeypatch.setenv("N2WATCH_PASSWORD_HASH_MEMORY_KIB", "19456")
    monkeypatch.setenv("N2WATCH_PASSWORD_HASH_PARALLELISM", "1")
    arguments = ["--username", "root", "--email", "root@example.org", "--password-stdin"]

    assert create_admin.main(arguments, stdin=io.StringIO(PASSWORD + "\n")) == 0
    assert create_admin.main(arguments, stdin=io.StringIO(PASSWORD + "\n")) == 1

    output = capsys.readouterr()
    assert "already exists" in output.err
    assert PASSWORD not in output.out + output.err


# C2, C3: signing in


def test_signing_in_sets_a_strict_session_cookie_and_reveals_the_user(
    settings: Settings, client: TestClient
) -> None:
    create_administrator(settings)

    response = sign_in(client, username="ROOT")

    assert response.status_code == HTTPStatus.NO_CONTENT
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/", "Max-Age=1209600"):
        assert attribute in cookie
    me = client.get("/me")
    assert me.status_code == HTTPStatus.OK
    assert me.json() | {"id": "-"} == {
        "id": "-",
        "username": "root",
        "email": "root@example.org",
        "role": "admin",
    }


def test_only_the_hash_of_the_session_token_is_stored(
    settings: Settings, client: TestClient
) -> None:
    create_administrator(settings)
    sign_in(client)
    token = client.cookies[SESSION_COOKIE]

    engine = create_engine(settings.database_url.get_secret_value())
    with engine.connect() as connection:
        stored = connection.execute(text("SELECT * FROM sessions")).one()
    engine.dispose()
    assert all(token not in str(value) for value in stored)
    assert len(token) >= 43  # 32 random bytes, base64


# C4, C5: who is turned away at sign-in


def test_a_wrong_password_and_an_unknown_username_get_the_same_answer(
    settings: Settings, client: TestClient
) -> None:
    create_administrator(settings)

    wrong_password = sign_in(client, password="not the password")
    unknown_user = sign_in(client, username="nobody")

    for response in (wrong_password, unknown_user):
        assert response.status_code == HTTPStatus.UNAUTHORIZED
        assert "set-cookie" not in response.headers
    assert without_request_id(wrong_password) == without_request_id(unknown_user)
    assert wrong_password.json()["code"] == "invalid_credentials"


@pytest.mark.parametrize("status", [UserStatus.PENDING, UserStatus.REJECTED, UserStatus.SUSPENDED])
def test_an_account_that_is_not_active_cannot_sign_in(
    settings: Settings, client: TestClient, status: UserStatus
) -> None:
    add_user(settings, "alice", status)

    response = sign_in(client, username="alice")

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert response.json()["code"] == "account_not_active"
    assert "set-cookie" not in response.headers


def test_a_wrong_password_for_an_account_that_is_not_active_reveals_nothing(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "alice", UserStatus.PENDING)

    wrong_password = sign_in(client, username="alice", password="not the password")
    unknown_user = sign_in(client, username="nobody", password="not the password")

    assert wrong_password.status_code == HTTPStatus.UNAUTHORIZED
    assert without_request_id(wrong_password) == without_request_id(unknown_user)


# C6: who a session lets through


def test_no_cookie_or_a_made_up_one_is_not_authenticated(client: TestClient) -> None:
    for token in (None, "made-up", "x" * 43):
        response = me_with(client, token)
        assert response.status_code == HTTPStatus.UNAUTHORIZED
        assert response.json()["code"] == "not_authenticated"


def test_an_expired_session_is_not_authenticated(settings: Settings, client: TestClient) -> None:
    create_administrator(settings)
    sign_in(client)
    token = client.cookies[SESSION_COOKIE]

    run_sql(settings, "UPDATE sessions SET expires_at = now() - interval '1 second'")

    response = me_with(client, token)
    assert response.status_code == HTTPStatus.UNAUTHORIZED
    assert response.json()["code"] == "not_authenticated"


def test_a_session_of_an_account_no_longer_active_is_not_authenticated(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "alice", UserStatus.ACTIVE)
    sign_in(client, username="alice")
    token = client.cookies[SESSION_COOKIE]

    set_status(settings, "alice", UserStatus.SUSPENDED)

    response = me_with(client, token)
    assert response.status_code == HTTPStatus.UNAUTHORIZED
    assert response.json()["code"] == "not_authenticated"


# C7: signing out, and signing in again


def test_signing_out_revokes_the_session_and_clears_the_cookie(
    settings: Settings, client: TestClient
) -> None:
    create_administrator(settings)
    sign_in(client)
    token = client.cookies[SESSION_COOKIE]

    response = client.post("/auth/logout")

    assert response.status_code == HTTPStatus.NO_CONTENT
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert me_with(client, token).status_code == HTTPStatus.UNAUTHORIZED


def test_signing_in_again_revokes_the_session_already_held(
    settings: Settings, client: TestClient
) -> None:
    create_administrator(settings)
    sign_in(client)
    first = client.cookies[SESSION_COOKIE]

    sign_in(client)
    second = client.cookies[SESSION_COOKIE]

    assert second != first
    assert me_with(client, first).status_code == HTTPStatus.UNAUTHORIZED
    assert me_with(client, second).status_code == HTTPStatus.OK


# C8: repeated failures


@pytest.mark.parametrize("username", ["root", "nobody"])
def test_after_repeated_failures_even_the_right_password_is_refused_for_a_while(
    settings: Settings, client: TestClient, username: str
) -> None:
    create_administrator(settings)
    for _ in range(FAILURE_LIMIT):
        assert (
            sign_in(client, username=username, password="wrong").status_code
            == HTTPStatus.UNAUTHORIZED
        )

    response = sign_in(client, username=username)

    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert response.json()["code"] == "too_many_attempts"
    assert int(response.headers["retry-after"]) > 0
    assert "set-cookie" not in response.headers


def test_attempts_are_counted_per_username_whatever_its_case(
    settings: Settings, client: TestClient
) -> None:
    create_administrator(settings)
    for spelling in ("ROOT", "Root", "rOOt")[:FAILURE_LIMIT]:
        sign_in(client, username=spelling, password="wrong")

    assert sign_in(client, username="root").status_code == HTTPStatus.TOO_MANY_REQUESTS


def test_a_hash_made_at_an_older_cost_is_replaced_at_sign_in(
    settings: Settings, client: TestClient
) -> None:
    older_cost = settings.model_copy(update={"password_hash_time_cost": 3})
    engine = create_engine(settings.database_url.get_secret_value())
    with engine.begin() as connection:
        connection.execute(
            insert(User).values(
                username="alice",
                email="alice@example.org",
                password_hash=asyncio.run(PasswordHasher(older_cost).hash(PASSWORD)),
                role=UserRole.USER,
                status=UserStatus.ACTIVE,
            )
        )

    assert sign_in(client, username="alice").status_code == HTTPStatus.NO_CONTENT

    with engine.connect() as connection:
        stored = connection.execute(text("SELECT password_hash FROM users")).scalar_one()
    engine.dispose()
    assert ",t=2," in stored


# C10: nothing secret in logs


def test_no_password_token_or_hash_reaches_the_logs(
    settings: Settings, client: TestClient, captured_logs: CapturedLogs
) -> None:
    create_administrator(settings)

    sign_in(client, password="wrong-password-value")
    sign_in(client)
    token = client.cookies[SESSION_COOKIE]
    client.get("/me")
    client.post("/auth/logout")

    logged = captured_logs.text()
    assert logged
    for secret in (PASSWORD, "wrong-password-value", token, "$argon2"):
        assert secret not in logged
