"""WI-001 C4: the migrations upgrade an empty database to the latest revision and back.

Also: the migrated schema has the tables, columns, types, indexes and unique
and foreign keys the code declares, so that editing one without the other
fails here (ADR-0004 keeps both in step by hand). Alembic does not compare
check constraints, defaults, identity columns, or an index's condition, method
and operator class; a second test builds the declared tables beside the
migrated ones and compares those.
"""

import uuid

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import TextClause, create_engine, make_url, text

from nt2w.all_tables import metadata
from tests.integration.conftest import alembic_config

CHECK_CONSTRAINTS = text(
    "SELECT tables.relname, checks.conname, pg_get_constraintdef(checks.oid)"
    " FROM pg_constraint AS checks"
    " JOIN pg_class AS tables ON tables.oid = checks.conrelid"
    " JOIN pg_namespace AS schemas ON schemas.oid = tables.relnamespace"
    " WHERE checks.contype = 'c' AND schemas.nspname = :schema"
)
COLUMN_DEFAULTS = text(
    "SELECT table_name, column_name, column_default, generation_expression, identity_generation"
    " FROM information_schema.columns"
    " WHERE table_schema = :schema AND table_name <> 'alembic_version'"
)
# The definition names its schema once, before the table: left out, so that two schemas compare.
INDEXES = text(
    "SELECT indexname, replace(indexdef, ' ON ' || schemaname || '.', ' ON ')"
    " FROM pg_indexes"
    " WHERE schemaname = :schema AND tablename <> 'alembic_version'"
)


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


def test_the_migrated_schema_matches_the_declared_tables(migrated_database_url: str) -> None:
    engine = create_engine(migrated_database_url)
    try:
        with engine.connect() as connection:
            differences = compare_metadata(MigrationContext.configure(connection), metadata)
    finally:
        engine.dispose()

    assert differences == []


@pytest.mark.parametrize(
    "query", [CHECK_CONSTRAINTS, COLUMN_DEFAULTS, INDEXES], ids=["checks", "defaults", "indexes"]
)
def test_the_migrated_schema_has_the_declared_checks_defaults_and_indexes(
    migrated_database_url: str, query: TextClause
) -> None:
    """What Alembic does not compare: PostgreSQL builds both schemas and describes each in its own words."""
    engine = create_engine(migrated_database_url)
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE SCHEMA declared"))
            metadata.create_all(
                connection.execution_options(schema_translate_map={None: "declared"})
            )
        with engine.connect() as connection:
            migrated = {tuple(row) for row in connection.execute(query, {"schema": "public"})}
            declared = {tuple(row) for row in connection.execute(query, {"schema": "declared"})}
    finally:
        engine.dispose()

    assert migrated == declared


def test_the_migration_refuses_a_database_whose_lower_case_search_would_not_work(
    postgres_server_url: str,
) -> None:
    """WI-020: in the C locale lower() knows only ASCII, so search would miss "CAFÉ" for "café"."""
    name = f"test_{uuid.uuid4().hex}"
    administrator = create_engine(postgres_server_url, isolation_level="AUTOCOMMIT")
    with administrator.connect() as connection:
        connection.execute(text(f"CREATE DATABASE \"{name}\" TEMPLATE template0 LOCALE 'C'"))
    try:
        url = make_url(postgres_server_url).set(database=name).render_as_string(hide_password=False)
        with pytest.raises(Exception, match="lower\\(\\) maps one character to one"):
            command.upgrade(alembic_config(url), "head")
    finally:
        with administrator.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        administrator.dispose()
