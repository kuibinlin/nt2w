# WI-027: The database is backed up on its own, the key separately, and a restore has been rehearsed

- **Status:** Done
- **Milestone:** M6 (roadmap M6, slice 3)
- **Requirements:** §12 (operations: documented backup, restore and migration process), §17.8 (automated backups, encrypted key backup, tested restoration), §18.5 (separate backups of the database and the key, Redis rebuilt from the database, rehearsed rollback)
- **Spec sections:** §12, §17.8, §18.3, §18.5
- **Depends on:** WI-016 (the notification key) · ADR-0004 (one migration) · ADR-0021 (alerts, built by WI-026) · ADR-0023 (this item's service, accepted under delegation)

## Outcome

An operator's database is dumped automatically, on an interval, into a volume or a folder of their choosing, and only the newest few dumps are kept. The notification key, which the dumps cannot open, is backed up apart from them, encrypted with a passphrase. `make backup` takes a dump now, `make restore BACKUP=<file>` puts one back, and a test proves that what comes back is what went in. Each backup's outcome is recorded where the alert check of WI-026 can read it, and `docs/operations/backup-and-restore.md` says how to do all of it.

## In scope

- A `backup` service in `compose.yaml`, built on the pinned PostgreSQL image (ADR-0023): `nt2w-backup schedule` takes a custom-format `pg_dump` whenever the newest dump is older than the interval, writes it under a temporary name, renames it when it is whole, and removes the oldest beyond the kept count.
- Settings, in `.env.example`: `NT2W_BACKUP_INTERVAL_HOURS` (24), `NT2W_BACKUP_KEEP` (7), `NT2W_BACKUP_FOLDER` (a named volume unless set to a host folder).
- Table `backup_runs` in the one migration (ADR-0004): start and end, success, file name, size, a short reason; no secret. A feature package `nt2w.backups` with `latest_backup(session)`.
- `nt2w-restore`: restores a dump into a new database and swaps it in only when that worked.
- `make backup`, `make restore BACKUP=<file>` (stops the stack, restores, empties Redis, starts again so the migrate job runs), `make backup-key KEY_BACKUP=<file>` and `make restore-key KEY_BACKUP=<file>`.
- `docs/operations/backup-and-restore.md`: backups, the key, restore, Redis, migrations forward and back, image rollback.

## Out of scope

- The alert "last backup failed or too old" and its settings: WI-026 (ADR-0021). Its call into this item is written under Follow-ups.
- Copying dumps off the machine (another disk, another site): the operator's own tool; the document says what to copy.
- Encrypting the dumps themselves: they hold no credential in clear (WI-016 encrypts them); the folder's protection is the operator's. See Follow-ups.
- Point-in-time recovery (WAL archiving): not asked for; a daily dump is the first release's promise.
- The stack test (`scripts/stack-test.sh`, WI-025) and the browser tests.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | A backup is a custom-format dump that `pg_restore` reads, named by its UTC time, readable by its owner only, never left half-written under its final name; after it the newest `NT2W_BACKUP_KEEP` dumps remain and nothing else in the folder is touched | integration | Runs `nt2w-backup once` in a PostgreSQL container of the pinned image against a migrated database: `pg_restore --list` reads the file, mode 600; with older dumps, `notes.txt` and an operator's `nt2w-before-upgrade.dump` present, only the oldest timestamped dumps beyond the count go |
| C2 | The schedule backs up when the newest dump is older than the interval, and otherwise waits until it is due | integration | `nt2w-backup schedule` with a two-day-old dump makes a new one; with a fresh dump it announces the exact due time, makes none, and removes the partial file a killed dump left |
| C3 | Each backup's outcome is recorded: times, success, file name and size, or a short reason; `latest_backup` returns the latest run and the latest success | integration | A success row with the file's real size; a failure (folder not writable) with its reason, no file, the older dump kept; a database that cannot be reached: no file, no partial file; `latest_backup` on no rows, successes, a failure after a success, only failures; the table refuses an incomplete row |
| C4 | A rehearsed restore: a seeded database, dumped and restored into an empty database, has the same schema, rows and migration revision, and its encrypted credentials open with the key restored from the key backup | integration | Seeds two users' library and a notification destination, dumps, restores under another name, compares every table's rows, columns, indexes, constraints and extensions (checking the seeded tables are not empty), and decrypts the destination with the restored key |
| C5 | A restore replaces a database that holds other data, from a file or from standard input; a damaged or wrong file leaves the current database as it was and no half-restored database behind; a restore stopped between its two renames is not made worse by the next | integration | Restores over a database with different rows; a truncated dump and a file that is not a dump, each as a file and on standard input: each fails, the rows are unchanged, no `_restoring` database remains; with `_previous` present the next restore refuses and touches nothing |
| C6 | The key backup holds the key only encrypted, readable by its owner only, never printed; restoring it with the passphrase puts that key into `.env`; a wrong passphrase changes nothing; neither overwrites a file it was not meant to | integration | Runs `scripts/notification-key.sh` on a made-up `.env`: the file has no trace of the key, mode 600, output without key or passphrase; a round trip into another `.env` gives the key back with the other lines kept; a wrong passphrase, a file that is not a key backup and an answer other than `replace` each leave `.env` as it was; an existing backup file is not overwritten; a placeholder key is refused |
| C7 | The backup service runs the same PostgreSQL image as the database, so its client tools match the server; it gets the database's password and not the notification key; its folder is a named volume unless the operator names a host folder | integration | `backup/Dockerfile`'s base equals compose's postgres image; `docker compose config` with `.env.example` and with `NT2W_BACKUP_FOLDER` set; the WI-022 key test still names only api and worker |
| C8 | Bad settings stop the service with a message naming the variable | integration | `NT2W_BACKUP_KEEP` 0 and 07, `NT2W_BACKUP_INTERVAL_HOURS` often, 721 and twenty nines: exit status 2 and the variable named |

Failure cases: crash or interruption (C2: the partial file; C5: damaged dump, a swap stopped half-way), bad input (C5: not a dump; C6: wrong passphrase, not a key backup; C8), a folder that cannot be written and a database that cannot be reached (C3). No user-facing data is added: no route returns backup state in this item, so there is no second-user case; WI-026's page shows it to administrators.

## Approach

**Where the dumps are made (ADR-0023).** `pg_dump` must match the server's major version, and the PostgreSQL image already pinned for the database has exactly that `pg_dump`. A small `backup` service is built `FROM` that image, with two shell scripts and a `/backups` folder owned by its `postgres` user, and runs as that user. The backend image would need PostgreSQL's client tools added from another apt source, a new dependency that could drift from the server; a cron container or a host cron job would add a tool or tie backups to the host. A test fails if the `FROM` line and compose's postgres image differ.

**When.** The service wakes when the newest dump is due (its time plus the interval), not on a clock time, so a restarted or long-stopped stack backs up at once and a restart does not cause an extra dump. After a failure it tries again in 15 minutes. Only names of the service's own form (`nt2w-<UTC time>.dump`) are counted, timed from or removed.

**What is recorded.** `backup_runs` in PostgreSQL, written with `psql` and its variables (no text is pasted into SQL). If the database itself is down nothing can be recorded; then the alert's "too old" condition catches it, which is why the latest success is returned as well as the latest run.

**Restore.** Into `<database>_restoring` first; then the current database is renamed `<database>_previous`, the new one takes its name, and `_previous` is dropped, so the data is never in no database. A failed restore drops only the new one; a `_previous` left by an interrupted swap makes the next restore stop and say how to recover. `make restore` stops the stack, restores, deletes Redis's volume (Redis holds no truth: the dispatcher republishes every queued job from PostgreSQL's jobs and outbox), and starts the stack, whose `migrate` job brings an older schema up to date.

**The key.** `NT2W_NOTIFICATION_KEY` lives in `.env`, never in the database, so no dump can contain it. `scripts/notification-key.sh` encrypts the `.env` line with `openssl enc` (AES-256-CBC, PBKDF2 with 600,000 iterations), asking for a passphrase, into a file the operator names; restore decrypts and replaces the line, asking for `replace` when `.env` holds another valid key. OpenSSL is already needed by `make install`. `NT2W_KEY_BACKUP_PASSPHRASE` gives the passphrase to an unattended run; the tests use it.

## Steps

1. Work item, ADR-0023.
2. `backup_runs` and `nt2w.backups.latest_backup` (C3).
3. The image and `nt2w-backup` (C1, C2, C3, C8), the compose service and settings (C7).
4. `nt2w-restore` and the rehearsal (C4, C5).
5. The key backup (C6) and the make targets.
6. The operator document; traceability; a run of the real targets under a separate Compose project.
7. Checks, review, Evidence.

## Progress

2026-12-09: started from `part-two` (697a8d5); built in steps 1 to 6; change review done and its findings handled; `make check` run after the last code change; the real targets run by hand under a separate Compose project. In review.

2026-12-10: merged into `main` with pull request #3 (squash commit `5cb78b6`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`; change review)
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking (no new image or tool: the backup image is built from the pinned postgres image; its use is added to that row of `docs/dependency-baseline.md`)
- [x] No secret, credential or transcript text in logs, fixtures or commits (keys in tests are generated at run time)
- [x] The schema change is in `0001_initial` and builds from empty
- [x] Specification, ADRs, open decisions and code agree (spec edits needed are listed under Follow-ups)
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

`make check` on 2026-12-09 at 0a589bb (after the last code change, 730954e; 0a589bb changes only the operator document): exit 0. "All checks passed!", "Contracts: 1 kept, 0 broken.", "Success: no issues found in 251 source files", "1461 passed in 169.91s"; Vitest "Test Files 20 passed (20)", "Tests 221 passed (221)"; API types up to date.

`uv run --locked pytest tests/integration/backups`: "32 passed".

Tests by criterion, in `backend/tests/integration/backups/`:

- C1: `test_backup_service.py::test_c1_a_backup_is_a_whole_custom_format_dump_named_by_its_time`, `::test_c1_only_the_newest_dumps_are_kept_and_other_files_are_left_alone`.
- C2: `test_backup_service.py::test_c2_the_schedule_backs_up_when_the_newest_dump_is_older_than_the_interval`, `::test_c2_the_schedule_waits_while_the_newest_dump_is_younger_than_the_interval`.
- C3: `test_backup_service.py::test_c3_each_backup_is_recorded_with_its_file_and_size`, `::test_c3_a_failed_backup_is_recorded_with_its_reason_and_leaves_no_partial_file`, `::test_c3_a_backup_of_a_database_it_cannot_reach_fails_without_a_file`; `test_latest_backup.py` (five tests).
- C4: `test_restore.py::test_c4_a_seeded_database_dumped_and_restored_into_an_empty_one_is_the_same`.
- C5: `test_restore.py::test_c5_a_restore_replaces_a_database_that_holds_other_data[file|standard input]`, `::test_c5_a_damaged_or_wrong_file_leaves_the_current_database_as_it_was[truncated|not-a-dump × file|standard input]`, `::test_c5_after_a_restore_stopped_between_its_renames_the_next_one_touches_nothing`.
- C6: `test_notification_key_backup.py` (eight tests).
- C7: `test_backup_compose.py` (three tests); `backend/tests/integration/test_compose_notification_key.py` still passes with the new service.
- C8: `test_backup_service.py::test_c8_a_bad_setting_stops_the_service_and_names_the_variable`.

Checked to fail without the behaviour (each change reverted afterwards):

- `nt2w-restore` leaving out one table (`--exclude-table=transcript_segments`): C4 fails.
- The dump pattern widened back to `nt2w-*.dump`: C1 fails. The partial-file sweep removed: C2 fails.

By hand, under `COMPOSE_PROJECT_NAME=nt2w-backup-test NT2W_PORT=3905`, torn down with `docker compose down --volumes` after each run (no volume of the project left):

- 2026-12-09, at f905577 plus the uncommitted restore scripts:
  - `make up`: every service healthy, `backup` included. The service's log: "Backing up every 24 hours, keeping the newest 7", "Backed up to nt2w-20261209T155842Z.dump (46641 bytes)", "Next backup at 2026-12-10T15:58:42Z". One `backup_runs` row with that file and size.
  - A channel inserted, `make backup` ("Backed up to nt2w-20261209T155902Z.dump"), a second channel inserted. `echo restore | make restore BACKUP=nt2w-20261209T155902Z.dump`: exit 0, "Restored the database nt2w from /backups/nt2w-20261209T155902Z.dump", Redis's volume deleted, every service healthy again, only the first channel left.
  - The first dump copied out with `docker compose cp`, then restored from that host path (standard input): exit 0, no channels.
  - A host file cut to 20,000 bytes: exit 2, "pg_restore: error: could not read from input file: end of file", "the database nt2w is unchanged"; only `nt2w`, `postgres` and the templates left.
  - Found: dumps were mode 644. Fixed with `umask 077` (2eef43a).
- 2026-12-09, at 730954e (the swap by renames): `make up` healthy; dumps now `-rw-------`; `echo restore | make restore BACKUP=nt2w-20261209T160914Z.dump`: exit 0, only the first channel left, no `_restoring` or `_previous` database, every service healthy.

Change review (change-reviewer). Its verdict: ready after small fixes. What was done about each finding:

1. Fixed (730954e): a restore stopped between dropping the database and renaming the new one left no `nt2w`, and the next run dropped the restored copy. It now renames the current database to `_previous`, renames the new one in, and drops `_previous`; a `_previous` that is found stops the next restore. Tested.
2. Fixed: the standard-input path (`make restore` with a host file) is now tested, for success and for damaged files. It had also been run by hand.
3. Fixed: the partial-file sweep is now tested.
4. Fixed: the dump pattern was `nt2w-*.dump`, which would have counted an operator's own `nt2w-before-upgrade.dump` as the newest. It is now the timestamped form only. Tested.
5. Fixed: `make restore-key` replaced another valid key in `.env` silently. It now asks for `replace`, and the document says to back the current key up first. Tested.
6. Fixed: dash accepted a number of 20 digits. Five digits or more are now refused. Tested.
7. Fixed: the comment wrongly said the schedule stops at once.
8. Fixed: the host script's fallback function now comes first, and its message no longer claims the database is unchanged (nt2w-restore says what happened).
- Also fixed: a failed `awk` or `mv` could have left `.env.restoring` holding the key; a trap removes it.
- Not changed: the C3 "unwritable folder" test cannot leave a partial file. The "cannot reach" test does exercise the partial file's removal, as the reviewer noted.

Not verified:

- §18.5's "rehearse rollback of application images and schema changes". It is documented, but no image or schema rollback was run: there is no earlier release to go back to, and the schema is one revision (ADR-0004).
- `make backup-key` and `make restore-key` against a real `.env`. They were run only on made-up files in the tests: the rules forbid reading `.env`.
- Decryption with Linux OpenSSL of a key backup written on this Mac. Checked once by hand: LibreSSL 3.3.6 encrypted, OpenSSL 4.1.0 decrypted, with the same options. The pinned image's OpenSSL 3.5.9 was not tried.
- A host folder (`NT2W_BACKUP_FOLDER`) on Linux with owner 999. Only the named volume was used, and the bind form was checked in `docker compose config`.
- A dump of a large database, and how long it takes.
- A stop of the service in the middle of a long dump. This is covered by reading the code and the sweep test only.

## Follow-ups

- **WI-026, the alert "last backup failed or too old" (ADR-0021).** Call `nt2w.backups.service.latest_backup(session: AsyncSession) -> BackupState` from the scheduler's health check. `backups` sits on the `backups | download | jobs | videos` line of the import contract, so any feature above it may import its `service.py`. `BackupState.latest` is the latest backup by finish time, failed or not. `BackupState.latest_success` is the latest that worked. Each is a `Backup` (`started_at`, `finished_at`, timezone-aware UTC; `succeeded`; `file_name`; `size_bytes`; `failure`, a short fixed reason, never a secret) or `None`. The condition is true when any of these holds:
  - `state.latest is not None and not state.latest.succeeded` (value: `latest.failure` and `latest.finished_at`);
  - `state.latest_success is not None and now - state.latest_success.finished_at > max_age` (value: the age in hours);
  - `state.latest_success is None` and the check has been running longer than `max_age`. A new installation has no backup for its first seconds, so this must not raise an alert at once; measure from the scheduler process's start, or from the oldest row if there is one.
  - A setting such as `NT2W_ALERT_BACKUP_MAX_AGE_HOURS`, default 26 (the 24-hour interval plus room for a slow dump), checked at start-up to be more than `NT2W_BACKUP_INTERVAL_HOURS` if the scheduler is given that too.
  - A backup that could not reach the database writes no row, which is why the age test is needed alongside the failure test.
  - The alert message holds no file path beyond the dump's name, and no secret.
- **Specification edits** (`/spec-change`):
  - §17.1's suggested containers: add `backup` (ADR-0023).
  - §10: the operational table `backup_runs`.
  - §17.8 and §18.5: point to `docs/operations/backup-and-restore.md` and name the key backup's form (`openssl enc`, AES-256-CBC, PBKDF2).
- **ADR-0023**, confirmed by the owner on 2026-12-10 (pull request #3): a new container (CLAUDE.md asks the owner first; done under delegation). Its delegated choices:
  - the interval and kept-count defaults (24 hours, 7);
  - unencrypted dumps protected by file mode only;
  - the key backup by `openssl enc` with a passphrase.
- `CLAUDE.md`'s Commands section could list `make backup`, `make restore`, `make backup-key` and `make restore-key`. Not edited, to avoid clashing with the parallel work items.
- Encrypting dumps at rest (for example `age` or `gpg` in the backup image) if the owner wants dumps safe on a shared disk. It would be a new tool, through `/dependency`.
- A rollback rehearsal of an image and a schema change, once there is a release with a kept deployment (ADR-0004's freeze). Then add a test that restores a dump of release N under the code of N+1.
- `backup_runs` grows by one row per backup, about 365 a year at the default. Pruning it can wait for the retention work (WI-029) if ever needed.
