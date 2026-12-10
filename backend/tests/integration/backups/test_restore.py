"""WI-027 C4, C5: a rehearsed restore, and a restore that fails without harm (spec §17.8, §18.5).

A database seeded through the usual fixtures (two users' library and a
notification destination) is dumped by `nt2w-backup` and restored by
`nt2w-restore`, as the stack does it, and the two databases are compared
table by table: schema, rows and migration revision. The destination's
credentials must open with the key that came back from the key backup.
"""

import re
import uuid
from collections.abc import Iterator
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from nt2w.core.settings import Settings
from nt2w.notifications.credentials import CredentialCipher
from tests.integration.backups.conftest import BackupServer, database_name
from tests.integration.backups.support import (
    env_file_with_key,
    key_script,
)
from tests.integration.conftest import TwoUsers
from tests.integration.library_support import TwoUserLibrary

# Made-up credentials in Telegram's format.
TELEGRAM = {"bot_token": "123456789:AAExampleExampleExampleExample_-123", "chat_id": "-1001234"}

# What a restore must bring back besides the rows: every column, index,
# constraint and extension.
SCHEMA_QUERIES = {
    "columns": """
        SELECT table_name, column_name, data_type, is_nullable, column_default, is_generated
        FROM information_schema.columns WHERE table_schema = 'public' ORDER BY 1, 2""",
    "indexes": """
        SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' ORDER BY 1""",
    "constraints": """
        SELECT conrelid::regclass::text, conname, contype, pg_get_constraintdef(oid)
        FROM pg_constraint WHERE connamespace = 'public'::regnamespace ORDER BY 1, 2""",
    "extensions": "SELECT extname, extversion FROM pg_extension ORDER BY 1",
}
SEEDED_TABLES = (
    "alembic_version",
    "users",
    "sessions",
    "channels",
    "subscriptions",
    "videos",
    "transcript_segments",
    "summaries",
    "processing_jobs",
    "notification_destinations",
)


def database_contents(database_url: str) -> dict[str, Any]:
    """The schema, and each table's row count and a digest of its rows in order."""
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            contents: dict[str, Any] = {
                name: connection.execute(text(query)).all()
                for name, query in SCHEMA_QUERIES.items()
            }
            contents["constraints"] = [
                (table, name, kind, without_casts(definition))
                for table, name, kind, definition in contents["constraints"]
            ]
            tables = connection.scalars(
                text(
                    "SELECT table_name FROM information_schema.tables"
                    " WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY 1"
                )
            ).all()
            # Skipped: the source records the backup in backup_runs after its dump,
            # so the restored copy cannot have that row.
            for table in tables:
                if table == "backup_runs":
                    continue
                contents[f"rows of {table}"] = connection.execute(
                    text(
                        "SELECT count(*), md5(coalesce(string_agg(row::text, E'\\n'"
                        f" ORDER BY row::text), '')) FROM \"{table}\" AS row"
                    )
                ).one()
            return contents
    finally:
        engine.dispose()


def without_casts(definition: str) -> str:
    """A constraint's definition without casts, brackets and spaces.

    PostgreSQL prints a check constraint read back from its own printed form
    with the casts placed differently: `(ARRAY['a'::character varying])::text[]`
    becomes `ARRAY[('a'::character varying)::text]`. Both mean the same.
    """
    return re.sub(r"::[a-z ]+(\[\])?|[() ]", "", definition)


@pytest.fixture
def restored_database_url(postgres_server_url: str) -> Iterator[str]:
    """The address of a database that does not exist yet: the restore makes it."""
    name = f"restored_{uuid.uuid4().hex}"
    yield make_url(postgres_server_url).set(database=name).render_as_string(hide_password=False)
    drop_databases(postgres_server_url, name, f"{name}_restoring", f"{name}_previous")


def drop_databases(server_url: str, *names: str) -> None:
    administrator = create_engine(server_url, isolation_level="AUTOCOMMIT")
    try:
        with administrator.connect() as connection:
            for name in names:
                connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    finally:
        administrator.dispose()


def back_up(server: BackupServer, database_url: str) -> str:
    """Take a backup of the database with the real script, and return the dump's name."""
    outcome = server.run(["nt2w-backup", "once"], database_name(database_url))
    assert outcome.exit_code == 0, outcome.output
    [name] = [name for name in server.backups() if name.endswith(".dump")]
    return name


def database_exists(server_url: str, name: str) -> bool:
    engine = create_engine(server_url)
    try:
        with engine.connect() as connection:
            return bool(
                connection.scalar(
                    text("SELECT EXISTS (SELECT FROM pg_database WHERE datname = :name)"),
                    {"name": name},
                )
            )
    finally:
        engine.dispose()


def add_other_user(database_url: str) -> None:
    """Data the backup does not have, as a database in use since the backup would."""
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (id, username, email, password_hash, role, status)"
                    " VALUES (gen_random_uuid(), 'later', 'later@example.org', 'x', 'user', 'active')"
                )
            )
    finally:
        engine.dispose()


def test_c4_a_seeded_database_dumped_and_restored_into_an_empty_one_is_the_same(
    backup_server: BackupServer,
    api_settings: Settings,
    two_users: TwoUsers,
    two_user_library: TwoUserLibrary,
    restored_database_url: str,
    tmp_path: Path,
) -> None:
    source_url = api_settings.database_url.get_secret_value()
    added = two_users.first.post(
        "/notification-destinations",
        json={"platform": "telegram", "name": "Phone", "fields": TELEGRAM},
    )
    assert added.status_code == HTTPStatus.CREATED, added.text
    # The key, backed up as an operator would, and restored on a new machine.
    assert api_settings.notification_key is not None
    key_backup = tmp_path / "notification-key.enc"
    old_machine = env_file_with_key(tmp_path, api_settings.notification_key.get_secret_value())
    new_machine = env_file_with_key(tmp_path, Fernet.generate_key().decode(), "new.env")
    assert key_script("backup", key_backup, old_machine).returncode == 0
    assert key_script("restore", key_backup, new_machine, answer="replace\n").returncode == 0
    dump = back_up(backup_server, source_url)

    outcome = backup_server.run(
        ["nt2w-restore", f"/backups/{dump}"], database_name(restored_database_url)
    )

    assert outcome.exit_code == 0, outcome.output
    source, restored = database_contents(source_url), database_contents(restored_database_url)
    for table in SEEDED_TABLES:
        row_count, _ = source[f"rows of {table}"]
        assert row_count > 0, f"{table} was not seeded: the comparison would prove nothing"
    assert restored == source
    restored_key = next(
        line.removeprefix("NT2W_NOTIFICATION_KEY=")
        for line in new_machine.read_text().splitlines()
        if line.startswith("NT2W_NOTIFICATION_KEY=")
    )
    engine = create_engine(restored_database_url)
    with engine.connect() as connection:
        encrypted = connection.scalar(
            text("SELECT encrypted_credentials FROM notification_destinations")
        )
    engine.dispose()
    assert CredentialCipher(SecretStr(restored_key)).decrypt(encrypted) == TELEGRAM


def restore_command(dump_path: str, given: str) -> list[str]:
    """nt2w-restore given the dump's path, or reading it from standard input as make restore does for a host file."""
    if given == "file":
        return ["nt2w-restore", dump_path]
    return ["sh", "-c", f"nt2w-restore < {dump_path}"]


GIVEN = pytest.mark.parametrize("given", ["file", "standard input"])


@GIVEN
def test_c5_a_restore_replaces_a_database_that_holds_other_data(
    given: str,
    backup_server: BackupServer,
    migrated_database_url: str,
    restored_database_url: str,
    postgres_server_url: str,
) -> None:
    dump = back_up(backup_server, migrated_database_url)
    restored = database_name(restored_database_url)
    assert backup_server.run(["nt2w-restore", f"/backups/{dump}"], restored).exit_code == 0
    add_other_user(restored_database_url)
    assert database_contents(restored_database_url) != database_contents(migrated_database_url)

    outcome = backup_server.run(restore_command(f"/backups/{dump}", given), restored)

    assert outcome.exit_code == 0, outcome.output
    assert database_contents(restored_database_url) == database_contents(migrated_database_url)
    for left_over in ("_restoring", "_previous"):
        assert not database_exists(postgres_server_url, restored + left_over)


@GIVEN
@pytest.mark.parametrize(
    "damage",
    [
        # Half of it: the restore fails part of the way through.
        pytest.param(
            'head -c "$(($(stat -c %s /backups/{dump}) / 2))" /backups/{dump}'
            " > /backups/damaged.dump",
            id="truncated",
        ),
        pytest.param("echo 'not a dump' > /backups/damaged.dump", id="not-a-dump"),
    ],
)
def test_c5_a_damaged_or_wrong_file_leaves_the_current_database_as_it_was(
    damage: str,
    given: str,
    backup_server: BackupServer,
    migrated_database_url: str,
    restored_database_url: str,
    postgres_server_url: str,
) -> None:
    dump = back_up(backup_server, migrated_database_url)
    restored = database_name(restored_database_url)
    assert backup_server.run(["nt2w-restore", f"/backups/{dump}"], restored).exit_code == 0
    add_other_user(restored_database_url)
    before = database_contents(restored_database_url)
    backup_server.shell(damage.format(dump=dump))

    outcome = backup_server.run(restore_command("/backups/damaged.dump", given), restored)

    assert outcome.exit_code == 1
    assert f"the database {restored} is unchanged" in outcome.output
    assert database_contents(restored_database_url) == before
    assert not database_exists(postgres_server_url, f"{restored}_restoring")


def test_c5_after_a_restore_stopped_between_its_renames_the_next_one_touches_nothing(
    backup_server: BackupServer,
    migrated_database_url: str,
    restored_database_url: str,
    postgres_server_url: str,
) -> None:
    dump = back_up(backup_server, migrated_database_url)
    restored = database_name(restored_database_url)
    assert backup_server.run(["nt2w-restore", f"/backups/{dump}"], restored).exit_code == 0
    # As if stopped after renaming the current database away, before the new one took its name.
    rename_database(postgres_server_url, restored, f"{restored}_previous")
    previous_url = (
        make_url(restored_database_url)
        .set(database=f"{restored}_previous")
        .render_as_string(hide_password=False)
    )
    kept = database_contents(previous_url)

    outcome = backup_server.run(["nt2w-restore", f"/backups/{dump}"], restored)

    assert outcome.exit_code == 1
    assert f"{restored}_previous exists" in outcome.output
    assert database_contents(previous_url) == kept
    assert not database_exists(postgres_server_url, restored)
    assert not database_exists(postgres_server_url, f"{restored}_restoring")


def rename_database(server_url: str, name: str, new_name: str) -> None:
    administrator = create_engine(server_url, isolation_level="AUTOCOMMIT")
    try:
        with administrator.connect() as connection:
            connection.execute(text(f'ALTER DATABASE "{name}" RENAME TO "{new_name}"'))
    finally:
        administrator.dispose()
