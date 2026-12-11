# ADR-0023: Backups are taken by a small service built on the database's own image, and the key is backed up apart

- **Status:** Accepted under delegation; confirmed by the owner on 2026-12-10 (pull request #3)
- **Date:** 2026-12-09
- **Decided by:** agent, under the owner's delegation (WI-027)
- **Closes:** none
- **Spec sections affected:** §17.1 (a `backup` container beside the suggested ones), §17.8, §18.5

## Context

§17.8 asks for automated `pg_dump` backups and an encrypted key backup; §18.5 for the database and the credential key to be backed up separately and the restore rehearsed. `pg_dump` and `pg_restore` must be of the server's major version or newer, so the tools must follow the database image whenever it is upgraded. The backend image is Python on Debian and has no PostgreSQL client tools. Adding a container is an architecture change (`.claude/rules/infra.md`).

## Options considered

| Option | For | Against |
|---|---|---|
| **A `backup` service built `FROM` the pinned postgres image, with a shell loop (chosen)** | Its `pg_dump` is the server's own build; no new image, package or tool; runs as the image's `postgres` user; a test keeps the two pins equal | One more container (small, idle between dumps); the loop is shell, not Python, so its two settings are checked in shell |
| A job in the scheduler process, calling `pg_dump` | No new container; Python settings | The backend image needs `postgresql-client-19` from PGDG's apt repository: a new source and a second place for the version, which can drift from the server |
| The host's cron running `docker compose exec postgres pg_dump` | No container | Depends on the host's scheduler and user; not part of the stack, so not tested or started with it |
| A third-party backup image (for example one built around `pg_dump` with cron) | Ready-made | A new image to vet, pin and follow; its tools must still match the server |

## Decision

The `backup` service in `compose.yaml` is built from `backup/Dockerfile`, whose `FROM` is the same image and digest as the `postgres` service. It runs `nt2w-backup schedule`: a custom-format dump whenever the newest is older than `NT2W_BACKUP_INTERVAL_HOURS`, the newest `NT2W_BACKUP_KEEP` kept, into a named volume or the host folder `NT2W_BACKUP_FOLDER`. Each outcome is a row in `backup_runs`, which `nt2w.backups.latest_backup` reads for the alert check (ADR-0021). `nt2w-restore` in the same image restores into a new database and swaps it in only when that worked.

The notification key is never in the database, so a dump cannot contain it. It is backed up by `make backup-key`, encrypted with a passphrase by `openssl enc` on the host, into a file the operator keeps apart from the dumps.

## Consequences

- An upgrade of the postgres image changes two lines, `compose.yaml` and `backup/Dockerfile`; `tests/integration/backups/test_backup_compose.py` fails until both agree.
- Backups run in the default stack, including the stack test and browser test stacks (one dump each at start).
- A dump is not encrypted: it holds every user's account, subscriptions and the content, but credentials only encrypted under the key. Where the dumps go off the machine, the operator encrypts them there (Follow-up in WI-027).
- Restoring replaces the whole database; Redis is emptied and rebuilt from PostgreSQL.

## How we will know it was wrong

A dump takes so long, or the database grows so large, that a daily full dump no longer fits the recovery point the owner needs: then WAL archiving or a physical backup tool replaces it.

## Amendment (2026-12-11; the owner's decision in the session that found it)

The `backup` service mounts a small `tmpfs` at `/var/lib/postgresql`. The postgres image declares that path a `VOLUME`, and the backup image inherits it; a Dockerfile cannot undo that. With nothing mounted there, each new backup container got an empty unnamed volume, and `make down` left it behind: 15 had gathered on the owner's Mac by 2026-12-11. `test_backup_compose.py` fails while any path the image declares has no mount of its own.

A dedicated client image (Debian slim with `postgresql-client-19` from PGDG's apt repository) was weighed again and not chosen. On a host that runs the database, the backup image shares the postgres image's layers and adds only the layers of its two scripts (20.5 kB and 24.6 kB in `docker history` on 2026-12-11), and its known vulnerabilities are the database's own, so a slim image would save little. It would add a package source, a signing key and a pinned package version that PGDG may later remove from its main repository.

Reopen this decision if the backup service runs on a different host from the database, so that the layers are no longer shared, or if the postgres image's known vulnerabilities make the scans of the backup image noisy.
