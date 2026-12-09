# WI-027: The database is backed up on its own, the key separately, and a restore has been rehearsed

- **Status:** In progress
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
| C1 | A backup is a custom-format dump that `pg_restore` reads, named by its UTC time, never left half-written under its final name; after it the newest `NT2W_BACKUP_KEEP` dumps remain and nothing else in the folder is touched | integration | Runs `nt2w-backup once` in a PostgreSQL container of the pinned image against a migrated database: `pg_restore --list` reads the file; with older dumps and an unrelated file present, only the oldest dumps beyond the count go |
| C2 | The schedule backs up when the newest dump is older than the interval, and otherwise waits until it is due | integration | `nt2w-backup schedule` with a two-day-old dump makes a new one; with a fresh dump it announces its next time and makes none |
| C3 | Each backup's outcome is recorded: times, success, file name and size, or a short reason; `latest_backup` returns the latest run and the latest success | integration | A success, then a failure (folder not writable): two rows, the failure has its reason and no file, no partial file is left, older dumps are kept; `latest_backup` on no rows, a success, and a failure after a success |
| C4 | A rehearsed restore: a seeded database, dumped and restored into an empty database, has the same schema, rows and migration revision, and its encrypted credentials open with the key restored from the key backup | integration | Seeds two users' library and a notification destination, dumps, restores under another name, compares every table's rows, columns, indexes, constraints and extensions, and decrypts the destination with the restored key |
| C5 | A restore replaces a database that holds other data; a damaged or wrong file leaves the current database as it was and no half-restored database behind | integration | Restores over a database with different rows; then a truncated dump and a file that is not a dump: each fails, the database's rows are unchanged, no `_restoring` database remains |
| C6 | The key backup holds the key only encrypted, readable by its owner only, never printed; restoring it with the passphrase puts that key into `.env`; a wrong passphrase changes nothing; neither overwrites a file it was not meant to | integration | Runs `scripts/notification-key.sh` on a made-up `.env`: the file has no trace of the key, mode 600, output without the key; a round trip into another `.env` gives the key back with the other lines kept; wrong passphrase leaves `.env` as it was; an existing backup file is not overwritten |
| C7 | The backup service runs the same PostgreSQL image as the database, so its client tools match the server; it gets the database's password and not the notification key; its folder is a named volume unless the operator names a host folder | integration | `backup/Dockerfile`'s base equals compose's postgres image; `docker compose config` with `.env.example` and with `NT2W_BACKUP_FOLDER` set; the WI-022 key test still names only api and worker |
| C8 | Bad settings stop the service with a message naming the variable | integration | `NT2W_BACKUP_KEEP=0` and `NT2W_BACKUP_INTERVAL_HOURS=often`: exit status 2 and the variable named |

Failure cases: crash or interruption (C1: the partial file; C5: damaged dump), bad input (C5: not a dump; C6: wrong passphrase; C8), a folder that cannot be written (C3). No user-facing data is added: no route returns backup state in this item, so there is no second-user case; WI-026's page shows it to administrators.

## Approach

**Where the dumps are made (ADR-0023).** `pg_dump` must match the server's major version, and the PostgreSQL image already pinned for the database has exactly that `pg_dump`. A small `backup` service is built `FROM` that image, with two shell scripts and a `/backups` folder owned by its `postgres` user, and runs as that user. The backend image would need PostgreSQL's client tools added from another apt source, a new dependency that could drift from the server; a cron container or a host cron job would add a tool or tie backups to the host. A test fails if the `FROM` line and compose's postgres image differ.

**When.** The service wakes when the newest dump is due (its time plus the interval), not on a clock time, so a restarted or long-stopped stack backs up at once and a restart does not cause an extra dump. After a failure it tries again in 15 minutes.

**What is recorded.** `backup_runs` in PostgreSQL, written with `psql` and its variables (no text is pasted into SQL). If the database itself is down nothing can be recorded; then the alert's "too old" condition catches it, which is why the latest success is returned as well as the latest run.

**Restore.** Into `<database>_restoring` first, then drop the current database and rename; a failed restore drops only the new one. `make restore` stops the stack, restores, deletes Redis's volume (Redis holds no truth: the dispatcher republishes every queued job from PostgreSQL's jobs and outbox), and starts the stack, whose `migrate` job brings an older schema up to date.

**The key.** `NT2W_NOTIFICATION_KEY` lives in `.env`, never in the database, so no dump can contain it. `scripts/notification-key.sh` encrypts the `.env` line with `openssl enc` (AES-256-CBC, PBKDF2 with 600,000 iterations), asking for a passphrase, into a file the operator names; restore decrypts and replaces the line. OpenSSL is already needed by `make install`.

## Steps

1. Work item, ADR-0023.
2. `backup_runs` and `nt2w.backups.latest_backup` (C3).
3. The image and `nt2w-backup` (C1, C2, C3, C8), the compose service and settings (C7).
4. `nt2w-restore` and the rehearsal (C4, C5).
5. The key backup (C6) and the make targets.
6. The operator document; traceability; a run of the real targets under a separate Compose project.
7. Checks, review, Evidence.

## Progress

2026-12-09: started.

## Done checklist

- [ ] Every criterion has a passing test
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] The schema change is in `0001_initial` and builds from empty
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
