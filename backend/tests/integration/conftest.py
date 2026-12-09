"""A real PostgreSQL and a real Redis for integration tests, started once per test run, and two signed-in users.

The servers run the same images as compose.yaml, read from that file so that
they cannot drift. Each test that asks for `empty_database_url` or
`migrated_database_url` gets a database of its own, created for it and dropped
afterwards.

`two_users` gives a test two ordinary accounts, each signed in to the same
running API, for the cross-user tests every resource needs (spec section 17.2):
the second user tries to reach what the first one made. `two_user_library`
gives those two users channels they share and channels of their own, with
videos, transcripts and summaries (see library_support.py), for every test of
what a user may see (FR-02).
"""

import asyncio
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import httpx2
import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, insert, select, text
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from nt2w.accounts import service as accounts
from nt2w.accounts.passwords import PasswordHasher
from nt2w.accounts.sessions import SESSION_COOKIE
from nt2w.accounts.tables import User, UserRole, UserStatus
from nt2w.channels.links import ChannelPage
from nt2w.channels.tables import Channel
from nt2w.channels.youtube import ChannelNotFound, FoundChannel
from nt2w.core.database import create_database_engine
from nt2w.core.settings import Settings
from nt2w.main import create_app
from nt2w.videos.tables import PublicationPrecision, TranscriptStatus, Video
from tests.integration.library_support import TwoUserLibrary, build_two_user_library

COMPOSE_FILE = Path(__file__).resolve().parents[3] / "compose.yaml"
ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def compose_image(name: str) -> str:
    """The pinned image compose.yaml uses for `name`, such as postgres or redis."""
    pattern = rf"^\s*image:\s*({name}:\S+)\s*$"
    match = re.search(pattern, COMPOSE_FILE.read_text(), re.MULTILINE)
    if match is None:
        raise RuntimeError(f"No {name} image found in {COMPOSE_FILE}")
    return match.group(1)


@pytest.fixture(scope="session")
def postgres_server_url() -> Iterator[str]:
    """The address of the test server's default database, as an administrator."""
    with PostgresContainer(compose_image("postgres"), driver="psycopg") as postgres:
        yield postgres.get_connection_url()


@pytest.fixture(scope="session")
def redis_server_url() -> Iterator[str]:
    """The address of a Redis shared by the test run; tests keep apart by stream name."""
    with RedisContainer(compose_image("redis")) as redis:
        yield redis_address(redis)


def redis_address(redis: RedisContainer) -> str:
    return f"redis://{redis.get_container_host_ip()}:{redis.get_exposed_port(redis.port)}/0"


@pytest.fixture
def empty_database_url(postgres_server_url: str) -> Iterator[str]:
    """The address of a new, empty database that only this test uses."""
    name = f"test_{uuid.uuid4().hex}"
    administrator = create_engine(postgres_server_url, isolation_level="AUTOCOMMIT")
    with administrator.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield make_url(postgres_server_url).set(database=name).render_as_string(hide_password=False)
    finally:
        with administrator.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        administrator.dispose()


def alembic_config(database_url: str) -> Config:
    """Alembic's configuration for a test database, leaving pytest's logging alone."""
    config = Config(ALEMBIC_INI)
    config.attributes["settings"] = Settings(database_url=SecretStr(database_url))
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture
def migrated_database_url(empty_database_url: str) -> str:
    """The address of a new database with the whole schema, for this test only."""
    command.upgrade(alembic_config(empty_database_url), "head")
    return empty_database_url


TEST_CHANNEL_YOUTUBE_ID = "UCtestchannel0000000000a"


async def add_discovered_video(
    connection: AsyncConnection, youtube_video_id: str, video_id: uuid.UUID | None = None
) -> uuid.UUID:
    """A video as discovery saves it, with no transcript yet, on a test channel made if missing."""
    await connection.execute(
        postgres_insert(Channel)
        .values(id=uuid.uuid4(), youtube_channel_id=TEST_CHANNEL_YOUTUBE_ID, name="Test channel")
        .on_conflict_do_nothing()
    )
    channel_id = await connection.scalar(
        select(Channel.id).where(Channel.youtube_channel_id == TEST_CHANNEL_YOUTUBE_ID)
    )
    inserted: uuid.UUID | None = await connection.scalar(
        insert(Video)
        .values(
            id=video_id or uuid.uuid4(),
            youtube_video_id=youtube_video_id,
            channel_id=channel_id,
            title="A test video",
            youtube_url=f"https://www.youtube.com/watch?v={youtube_video_id}",
            published_at=datetime(2026, 12, 7, 12, 0, tzinfo=UTC),
            publication_date=date(2026, 12, 7),
            publication_precision=PublicationPrecision.EXACT,
            transcript_status=TranscriptStatus.PENDING,
            transcript_truncated=False,
        )
        .returning(Video.id)
    )
    assert inserted is not None
    return inserted


@pytest.fixture
def api_settings(migrated_database_url: str) -> Settings:
    """Settings for an API on the test's database, with the cheapest hashing the bounds allow."""
    return Settings(
        database_url=SecretStr(migrated_database_url),
        password_hash_time_cost=2,
        password_hash_memory_kib=19_456,
        password_hash_parallelism=1,
        # A key made for this test only.
        notification_key=SecretStr(Fernet.generate_key().decode()),
    )


class FakeChannelResolver:
    """YouTube's channel pages, as a test sets them up; a page it was not given is not found.

    Every API the fixtures build uses this, so that no test reaches YouTube.
    """

    def __init__(self) -> None:
        self.channels: dict[str, FoundChannel] = {}
        self.failure: Exception | None = None
        self.pages_looked_up: list[str] = []

    def add(self, page_url: str, youtube_channel_id: str, name: str | None) -> None:
        self.channels[page_url] = FoundChannel(youtube_channel_id, name)

    async def resolve(self, page: ChannelPage) -> FoundChannel:
        self.pages_looked_up.append(page.url)
        if self.failure is not None:
            raise self.failure
        if page.url not in self.channels:
            raise ChannelNotFound
        return self.channels[page.url]


@pytest.fixture
def channel_resolver() -> FakeChannelResolver:
    return FakeChannelResolver()


class FakePlatforms:
    """Telegram, Google Chat and Slack, as a test sets them up: every request is recorded, none sent.

    Each request gets `answer` (200 by default), or raises `failure` when set.
    Every API the fixtures build uses this, so that no test reaches a chat platform.
    """

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.answer = httpx2.Response(200, text="ok")
        self.failure: Exception | None = None
        self.transport = httpx2.MockTransport(self._handle)

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.failure is not None:
            raise self.failure
        return httpx2.Response(
            self.answer.status_code, headers=self.answer.headers, content=self.answer.content
        )


@pytest.fixture
def fake_platforms() -> FakePlatforms:
    return FakePlatforms()


@pytest.fixture
def api_client(
    api_settings: Settings, channel_resolver: FakeChannelResolver, fake_platforms: FakePlatforms
) -> Iterator[TestClient]:
    """The whole API on the test's database. A request carries no session unless given one."""
    app = create_app(
        api_settings,
        channel_resolver=channel_resolver,
        notification_transport=fake_platforms.transport,
    )
    with TestClient(app) as client:
        yield client


@dataclass(frozen=True)
class SignedInUser:
    """An active account with a live session, making requests to the test's API."""

    id: uuid.UUID
    username: str
    session_token: str
    client: TestClient

    def request(
        self, method: str, path: str, headers: dict[str, str] | None = None, **options: Any
    ) -> httpx2.Response:
        # The client keeps no cookies of its own (nobody signs in through it),
        # so each request carries exactly this user's session.
        headers = {**(headers or {}), "cookie": f"{SESSION_COOKIE}={self.session_token}"}
        return self.client.request(method, path, headers=headers, **options)

    def get(self, path: str, **options: Any) -> httpx2.Response:
        return self.request("GET", path, **options)

    def post(self, path: str, **options: Any) -> httpx2.Response:
        return self.request("POST", path, **options)

    def patch(self, path: str, **options: Any) -> httpx2.Response:
        return self.request("PATCH", path, **options)

    def delete(self, path: str, **options: Any) -> httpx2.Response:
        return self.request("DELETE", path, **options)


class TwoUsers(NamedTuple):
    first: SignedInUser
    second: SignedInUser


@pytest.fixture
def two_users(api_settings: Settings, api_client: TestClient) -> TwoUsers:
    """Two ordinary accounts, "first" and "second", each signed in to the test's API."""
    return TwoUsers(
        first=sign_in_new_user(api_settings, api_client, "first"),
        second=sign_in_new_user(api_settings, api_client, "second"),
    )


@pytest.fixture
def two_user_library(api_settings: Settings, two_users: TwoUsers) -> TwoUserLibrary:
    """The two users of `two_users`, following overlapping channels with videos in each state."""
    return build_two_user_library(api_settings, two_users.first, two_users.second)


def sign_in_new_user(
    settings: Settings,
    client: TestClient,
    username: str,
    role: UserRole = UserRole.USER,
    must_change_password: bool = False,
) -> SignedInUser:
    """Create an active account and start a session for it, as signing in does."""
    password = f"{username} has a long enough password"

    async def create_and_sign_in() -> tuple[uuid.UUID, str]:
        passwords = PasswordHasher(settings)
        engine = create_database_engine(settings)
        try:
            # As in the API: objects stay readable after their transaction commits.
            async with AsyncSession(engine, expire_on_commit=False) as session:
                async with session.begin():
                    user_id = await session.scalar(
                        insert(User)
                        .values(
                            username=username,
                            email=f"{username}@example.org",
                            password_hash=await passwords.hash(password),
                            role=role,
                            status=UserStatus.ACTIVE,
                            must_change_password=must_change_password,
                        )
                        .returning(User.id)
                    )
                token = await accounts.sign_in(
                    session, passwords, username, password, timedelta(days=1), None
                )
        finally:
            await engine.dispose()
        assert user_id is not None
        return user_id, token

    user_id, token = asyncio.run(create_and_sign_in())
    return SignedInUser(id=user_id, username=username, session_token=token, client=client)
