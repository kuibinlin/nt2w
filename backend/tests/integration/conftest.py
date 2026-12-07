"""A real PostgreSQL and a real Redis for integration tests, started once per test run.

The servers run the same images as compose.yaml, read from that file so that
they cannot drift. Each test that asks for `empty_database_url` or
`migrated_database_url` gets a database of its own, created for it and dropped
afterwards.
"""

import re
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from n2watch.core.settings import Settings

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
