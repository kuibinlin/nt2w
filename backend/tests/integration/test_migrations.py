"""WI-001 C4: the migrations upgrade an empty database to the latest revision and back."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from pydantic import SecretStr
from sqlalchemy import create_engine, text

from n2watch.core.settings import Settings

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def _alembic_config(database_url: str) -> Config:
    config = Config(ALEMBIC_INI)
    config.attributes["settings"] = Settings(database_url=SecretStr(database_url))
    config.attributes["configure_logger"] = False
    return config


def _current_revision(database_url: str) -> str | None:
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            has_version_table = connection.execute(
                text("SELECT to_regclass('alembic_version') IS NOT NULL")
            ).scalar_one()
            if not has_version_table:
                return None
            revision: str | None = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
            return revision
    finally:
        engine.dispose()


def test_migrations_upgrade_an_empty_database_to_head_and_back(empty_database_url: str) -> None:
    config = _alembic_config(empty_database_url)
    head = ScriptDirectory.from_config(config).get_current_head()

    command.upgrade(config, "head")
    assert _current_revision(empty_database_url) == head

    command.downgrade(config, "base")
    assert _current_revision(empty_database_url) is None
