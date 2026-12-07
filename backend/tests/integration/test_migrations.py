"""WI-001 C4: the migrations upgrade an empty database to the latest revision and back.

Also that the revision builds the schema the table classes describe.
"""

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

import n2watch.jobs.tables  # noqa: F401  # registers the job tables on Base.metadata
from n2watch.core.database import Base
from tests.integration.conftest import alembic_config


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
    config = alembic_config(empty_database_url)
    head = ScriptDirectory.from_config(config).get_current_head()

    command.upgrade(config, "head")
    assert _current_revision(empty_database_url) == head

    command.downgrade(config, "base")
    assert _current_revision(empty_database_url) is None


def test_the_migrated_schema_matches_the_table_classes(migrated_database_url: str) -> None:
    """WI-008: the hand-written revision and the SQLAlchemy tables describe the same schema."""
    engine = create_engine(migrated_database_url)
    try:
        with engine.connect() as connection:
            differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    finally:
        engine.dispose()

    assert differences == []
