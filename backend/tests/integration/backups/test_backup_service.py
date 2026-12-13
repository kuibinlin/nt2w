"""WI-027 C1, C2, C3, C8: `nt2w-backup` dumps, keeps the newest, follows its interval and records each outcome."""

import re
from datetime import UTC, datetime

from sqlalchemy import create_engine, text

from tests.integration.backups.conftest import BackupServer, database_name

DUMP_NAME = re.compile(r"^nt2w-\d{8}T\d{6}Z\.dump$")
# Long enough for a dump of a test database on a slow machine; reached only on failure.
WAIT_SECONDS = 60


def backup_runs(database_url: str) -> list[dict[str, object]]:
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT started_at, finished_at, succeeded, file_name, size_bytes, failure"
                    " FROM backup_runs ORDER BY finished_at"
                )
            )
            return [dict(row._mapping) for row in rows]
    finally:
        engine.dispose()


def new_dumps(server: BackupServer, before: list[str]) -> list[str]:
    return [name for name in server.backups() if name not in before and DUMP_NAME.match(name)]


def test_c1_a_backup_is_a_whole_custom_format_dump_named_by_its_time(
    backup_server: BackupServer, migrated_database_url: str
) -> None:
    outcome = backup_server.run(["nt2w-backup", "once"], database_name(migrated_database_url))

    assert outcome.exit_code == 0, outcome.output
    [name] = backup_server.backups()
    assert DUMP_NAME.match(name), name
    assert f"Backed up to {name}" in outcome.output
    # It holds every account: readable by the backup service's user only.
    assert backup_server.shell(f"stat -c %a /backups/{name}").strip() == "600"
    contents = backup_server.shell(f"pg_restore --list /backups/{name}")
    assert "Format: CUSTOM" in contents
    assert "TABLE public backup_runs" in contents


def test_c1_only_the_newest_dumps_are_kept_and_other_files_are_left_alone(
    backup_server: BackupServer, migrated_database_url: str
) -> None:
    older = [f"nt2w-2020010{day}T030000Z.dump" for day in (1, 2, 3)]
    # An operator's own dump, named like the service's but not by a time.
    unrelated = ["notes.txt", "nt2w-before-upgrade.dump"]
    backup_server.shell("cd /backups && touch " + " ".join(older + unrelated))

    outcome = backup_server.run(
        ["nt2w-backup", "once"],
        database_name(migrated_database_url),
        {"NT2W_BACKUP_KEEP": "2"},
    )

    assert outcome.exit_code == 0, outcome.output
    [newest] = new_dumps(backup_server, older)
    assert backup_server.backups() == sorted([older[2], newest, *unrelated])
    assert "Removed nt2w-20200101T030000Z.dump, beyond the newest 2" in outcome.output


def test_c3_each_backup_is_recorded_with_its_file_and_size(
    backup_server: BackupServer, migrated_database_url: str
) -> None:
    # The service writes its times from the container's clock, which can run a second or more
    # behind the host's in a Docker virtual machine on a Mac, so the lower bound is read from
    # the same clock.
    before = datetime.fromtimestamp(int(backup_server.shell("date +%s")), UTC)

    outcome = backup_server.run(["nt2w-backup", "once"], database_name(migrated_database_url))

    assert outcome.exit_code == 0, outcome.output
    [name] = backup_server.backups()
    size_bytes = int(backup_server.shell(f"stat -c %s /backups/{name}"))
    [run] = backup_runs(migrated_database_url)
    assert run["succeeded"] is True
    assert run["file_name"] == name
    assert run["size_bytes"] == size_bytes
    assert run["failure"] is None
    assert isinstance(run["started_at"], datetime)
    assert isinstance(run["finished_at"], datetime)
    assert before <= run["started_at"] <= run["finished_at"]


def test_c3_a_failed_backup_is_recorded_with_its_reason_and_leaves_no_partial_file(
    backup_server: BackupServer, migrated_database_url: str
) -> None:
    kept = "nt2w-20200101T030000Z.dump"
    backup_server.shell(f"touch /backups/{kept}")
    # A folder the service cannot write to, as with a host folder of the wrong owner.
    backup_server.shell("chmod 500 /backups", user="root")

    outcome = backup_server.run(
        ["nt2w-backup", "once"], database_name(migrated_database_url), {"NT2W_BACKUP_KEEP": "1"}
    )

    assert outcome.exit_code == 1
    assert "Backup failed: pg_dump failed; see the backup service's log" in outcome.output
    # The older dump is kept: nothing is removed after a failure.
    assert backup_server.backups() == [kept]
    [run] = backup_runs(migrated_database_url)
    assert run == {
        "started_at": run["started_at"],
        "finished_at": run["finished_at"],
        "succeeded": False,
        "file_name": None,
        "size_bytes": None,
        "failure": "pg_dump failed; see the backup service's log",
    }


def test_c3_a_backup_of_a_database_it_cannot_reach_fails_without_a_file(
    backup_server: BackupServer, migrated_database_url: str
) -> None:
    outcome = backup_server.run(
        ["nt2w-backup", "once"],
        database_name(migrated_database_url),
        # Nothing listens on port 1: the database is down.
        {"PGPORT": "1"},
    )

    assert outcome.exit_code == 1
    assert "Backup failed: pg_dump failed" in outcome.output
    assert "The failure could not be recorded" in outcome.output
    assert backup_server.backups() == []
    assert backup_runs(migrated_database_url) == []


def test_c2_the_schedule_backs_up_when_the_newest_dump_is_older_than_the_interval(
    backup_server: BackupServer, migrated_database_url: str
) -> None:
    old = "nt2w-20200101T030000Z.dump"
    backup_server.shell(f"touch -d '2 days ago' /backups/{old}")

    outcome = run_schedule_until(
        backup_server, database_name(migrated_database_url), "Next backup at"
    )

    [made] = new_dumps(backup_server, [old])
    assert f"Backed up to {made}" in outcome
    assert "Backing up every 24 hours, keeping the newest 7" in outcome


def test_c2_the_schedule_waits_while_the_newest_dump_is_younger_than_the_interval(
    backup_server: BackupServer, migrated_database_url: str
) -> None:
    recent = "nt2w-20200101T030000Z.dump"
    backup_server.shell(f"touch -d '1 hour ago' /backups/{recent}")
    # Left by a dump killed with the service; the schedule removes it on starting.
    backup_server.shell("touch /backups/.nt2w-20200102T030000Z.dump.partial")
    written_at = int(backup_server.shell(f"stat -c %Y /backups/{recent}"))

    outcome = run_schedule_until(
        backup_server,
        database_name(migrated_database_url),
        "Next backup at",
        {"NT2W_BACKUP_INTERVAL_HOURS": "2"},
    )

    # Due two hours after the newest dump was written; nothing made meanwhile,
    # and the partial file is gone.
    due_at = datetime.fromtimestamp(written_at + 2 * 3600, UTC)
    assert f"Next backup at {due_at:%Y-%m-%dT%H:%M:%SZ}" in outcome
    assert backup_server.backups() == [recent]


def test_c8_a_bad_setting_stops_the_service_and_names_the_variable(
    backup_server: BackupServer, migrated_database_url: str
) -> None:
    database = database_name(migrated_database_url)
    for variable, value, bounds in (
        ("NT2W_BACKUP_KEEP", "0", "1 to 1000"),
        ("NT2W_BACKUP_KEEP", "07", "1 to 1000"),
        ("NT2W_BACKUP_INTERVAL_HOURS", "often", "1 to 720"),
        ("NT2W_BACKUP_INTERVAL_HOURS", "721", "1 to 720"),
        ("NT2W_BACKUP_INTERVAL_HOURS", "99999999999999999999", "1 to 720"),
    ):
        outcome = backup_server.run(["nt2w-backup", "schedule"], database, {variable: value})

        assert outcome.exit_code == 2, (variable, value)
        assert f"{variable} must be a whole number from {bounds}" in outcome.output
    assert backup_server.backups() == []


def run_schedule_until(
    server: BackupServer, database: str, line: str, environment: dict[str, str] | None = None
) -> str:
    """Start `nt2w-backup schedule`, wait until it prints `line`, stop it, and return what it printed."""
    outcome = server.run(
        [
            "sh",
            "-c",
            # The schedule runs in the background; this waits on its log, then
            # stops it as Docker would, and prints the log.
            "nt2w-backup schedule > /tmp/schedule.log 2>&1 & schedule=$!;"
            f" timeout {WAIT_SECONDS} sh -c \"until grep -q '{line}' /tmp/schedule.log;"
            ' do sleep 0.1; done"; waited=$?;'
            ' kill -TERM "$schedule"; wait "$schedule"; cat /tmp/schedule.log; exit "$waited"',
        ],
        database,
        environment,
    )
    assert outcome.exit_code == 0, outcome.output
    return outcome.output
