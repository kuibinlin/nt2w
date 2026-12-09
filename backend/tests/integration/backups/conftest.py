"""The backup service's scripts, run where they run in the stack: in the pinned PostgreSQL image.

The tests in this folder get a PostgreSQL server of their own, the same image
as compose.yaml's, with `nt2w-backup` and `nt2w-restore` installed as
`backup/Dockerfile` installs them, and an empty `/backups` for each test.
Every database fixture (`migrated_database_url`, `two_user_library`, …) is on
this server here, so a test seeds a database through the usual fixtures and
backs it up with the real script. The scripts reach the server over TCP with a
password, as the backup service does.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.container import ExecConfig

from tests.integration.conftest import compose_image

BACKUP_SOURCES = Path(__file__).resolve().parents[4] / "backup"
# Each script and the name backup/Dockerfile installs it under.
SCRIPTS = {"backup.sh": "nt2w-backup", "restore.sh": "nt2w-restore"}


@dataclass(frozen=True)
class Outcome:
    exit_code: int | None
    output: str
    """What the command printed, standard output and error together."""


@dataclass(frozen=True)
class BackupServer:
    """The test PostgreSQL server, in whose container the backup scripts run."""

    postgres: PostgresContainer

    def run(
        self, command: list[str], database: str, environment: dict[str, str] | None = None
    ) -> Outcome:
        """Run `command` as the backup service's user, against `database`."""
        result = self.postgres.exec(
            ExecConfig(
                command=command,
                user="postgres",
                environment={
                    "PGHOST": "127.0.0.1",
                    "PGUSER": self.postgres.username,
                    "PGPASSWORD": self.postgres.password,
                    "PGDATABASE": database,
                    **(environment or {}),
                },
            )
        )
        return Outcome(result.exit_code, result.output.decode())

    def shell(self, script: str, user: str = "postgres") -> str:
        """Run a line of shell in the container, failing the test if it fails."""
        result = self.postgres.exec(ExecConfig(command=["sh", "-c", script], user=user))
        assert result.exit_code == 0, result.output.decode()
        return result.output.decode()

    def backups(self) -> list[str]:
        """The names in /backups, hidden ones included, in order."""
        return sorted(self.shell("ls -A /backups").split())


@pytest.fixture(scope="session")
def backup_postgres() -> Iterator[PostgresContainer]:
    with PostgresContainer(compose_image("postgres"), driver="psycopg") as postgres:
        for source, installed_name in SCRIPTS.items():
            postgres.copy_into_container(
                (BACKUP_SOURCES / source).read_bytes(), f"/usr/local/bin/{installed_name}", 0o755
            )
        yield postgres


@pytest.fixture(scope="session")
def postgres_server_url(backup_postgres: PostgresContainer) -> str:
    """Every database fixture of these tests is on the server the scripts run beside."""
    return backup_postgres.get_connection_url()


@pytest.fixture
def backup_server(backup_postgres: PostgresContainer) -> BackupServer:
    """The server, with an empty /backups owned by the backup service's user, as in its image."""
    server = BackupServer(backup_postgres)
    server.shell(
        "rm -rf /backups && mkdir /backups && chown postgres:postgres /backups"
        " && chmod 700 /backups",
        user="root",
    )
    return server


def database_name(database_url: str) -> str:
    name = make_url(database_url).database
    assert name is not None
    return name
