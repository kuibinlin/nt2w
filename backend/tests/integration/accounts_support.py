"""Helpers for tests that need accounts: settings, users in any state, signing in."""

import asyncio
from collections.abc import Iterator

import httpx2
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, insert, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.accounts.passwords import PasswordHasher
from n2watch.accounts.service import create_first_administrator
from n2watch.accounts.sessions import SESSION_COOKIE
from n2watch.accounts.tables import User, UserRole, UserStatus
from n2watch.core.database import create_database_engine
from n2watch.core.settings import Settings
from n2watch.main import create_app

PASSWORD = "correct horse battery staple"


def account_settings(database_url: str, **overrides: object) -> Settings:
    """Settings for a test database, with the cheapest hashing the bounds allow."""
    return Settings.model_validate(
        {
            "database_url": SecretStr(database_url),
            "password_hash_time_cost": 2,
            "password_hash_memory_kib": 19_456,
            "password_hash_parallelism": 1,
            **overrides,
        }
    )


def app_client(settings: Settings) -> Iterator[TestClient]:
    """The application, over https so that the client keeps and sends the Secure cookie."""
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


def add_user(
    settings: Settings,
    username: str,
    status: UserStatus = UserStatus.ACTIVE,
    role: UserRole = UserRole.USER,
) -> None:
    """An account in the given state and role, written straight to the table."""
    engine = create_engine(settings.database_url.get_secret_value())
    with engine.begin() as connection:
        connection.execute(
            insert(User).values(
                username=username,
                email=f"{username}@example.org",
                password_hash=asyncio.run(PasswordHasher(settings).hash(PASSWORD)),
                role=role,
                status=status,
            )
        )
    engine.dispose()


def run_sql(settings: Settings, statement: str) -> list[tuple[object, ...]]:
    engine = create_engine(settings.database_url.get_secret_value())
    with engine.begin() as connection:
        result = connection.execute(text(statement))
        rows = [tuple(row) for row in result] if result.returns_rows else []
    engine.dispose()
    return rows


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
