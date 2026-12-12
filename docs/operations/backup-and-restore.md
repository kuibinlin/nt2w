# Backup and restore

How an operator keeps NT2W's data safe and gets it back (spec §12, §17.8, §18.5; ADR-0023, WI-027). Run every command from the repository's folder on the host.

## What holds what

| What | Where | Backed up by |
|---|---|---|
| Accounts, channels, subscriptions, videos, transcripts, summaries, jobs, settings, encrypted destination credentials | PostgreSQL | The `backup` service: dumps |
| The notification key, which opens those credentials | `.env` (`NT2W_NOTIFICATION_KEY`) | `make backup-key`, by hand, once |
| Job messages | Redis | Nothing: Redis holds no truth and is rebuilt from PostgreSQL |
| Speech and summary models | `model-cache`, `ollama-models` volumes | Nothing: downloaded again |
| The other secrets in `.env` (database and Redis passwords) | `.env` | Nothing needed: a new `make install` makes new ones, and a dump holds no password |

A dump holds every account (usernames, email addresses, password hashes) and all content, but never a credential in clear. The key is never in a dump. Keep the two apart: whoever has both can read every destination's bot token and webhook address.

## Automatic backups

The `backup` service starts with the stack. Whenever the newest dump is older than `NT2W_BACKUP_INTERVAL_HOURS` (24), it takes one: a `pg_dump` in custom format, named by its UTC time, such as `nt2w-20261209T030000Z.dump`. It keeps the newest `NT2W_BACKUP_KEEP` (7), removes older dumps and leaves other files alone. After a failure it tries again in 15 minutes. A stack stopped for longer than the interval backs up as soon as it starts.

- **Where.** By default a Docker volume, `<project>_backups`. To use a folder on the host, set `NT2W_BACKUP_FOLDER` in `.env` to its full path. The service runs as user 999, so on Linux: `sudo mkdir -p /srv/nt2w-backups && sudo chown 999:999 /srv/nt2w-backups && sudo chmod 700 /srv/nt2w-backups`. Dumps are written readable by that user only.
- **Now.** `make backup` takes one at once and prints its name.
- **Look.** `docker compose logs backup` shows each backup, its size and the next one's time. `docker compose exec backup ls -l /backups` lists the dumps.
- **Off the machine.** A dump on the same disk does not survive the disk. Copy dumps elsewhere with your own tool, from the host folder, or from the volume with `docker compose cp backup:/backups/<name> <destination>`. Encrypt them where they go.
- **Is it working?** Each backup, successful or not, is recorded in the `backup_runs` table with its time, its size and, on failure, a short reason. The alert check (ADR-0021, WI-026) tells administrators when the last backup failed or is too old. The age of the last success is checked too, since a backup that cannot reach the database cannot be recorded.

The dump's tools are those of the PostgreSQL image the database runs (`backup/Dockerfile` starts from the same image and digest), so they always match the server.

## The notification key

`NT2W_NOTIFICATION_KEY` encrypts each destination's credentials in the database. Without it, a restored database's destinations cannot be used, and each user must enter them again.

**Back it up** once, after `make install`, and again only if you change it:

```sh
make backup-key KEY_BACKUP=/path/apart/from/the/dumps/nt2w-notification-key.enc
```

It asks for a passphrase twice and writes the key encrypted with it (AES-256, the key derived with PBKDF2, 600,000 rounds, by `openssl enc`), readable by you only. It refuses to overwrite a file, and prints neither the key nor the passphrase. Keep the file and the passphrase apart from the dumps and from each other: for example, the file in a password manager or on another medium, and the passphrase in your head or in a different place.

**Put it back**, on the same machine or after `make install` on a new one:

1. On a machine in use, back up the key `.env` holds now with `make backup-key`: it may be the only one that opens its destinations.
2. `make restore-key KEY_BACKUP=/path/to/nt2w-notification-key.enc`, and give the passphrase. A wrong one changes nothing.
3. When `.env` already holds another key, as it does after `make install`, type `replace`. Any other answer leaves `.env` as it was.
4. `make up`, so that the services use it.

It replaces the `NT2W_NOTIFICATION_KEY` line of `.env`. With no one at the terminal, either command takes the passphrase from the variable `NT2W_KEY_BACKUP_PASSPHRASE`.

## Restore

```sh
make restore BACKUP=nt2w-20261209T030000Z.dump      # a dump in the backup folder
make restore BACKUP=/path/to/nt2w-20261209T030000Z.dump   # a file on this machine
```

Everything that changed after the dump was taken is lost: if the current database holds anything you might want, run `make backup` first. The command asks you to type `restore`, then:

1. stops the stack (`make down`) and starts PostgreSQL alone;
2. restores the dump into a new database, `nt2w_restoring`, and only when that has worked renames the current `nt2w` to `nt2w_previous`, the new one to `nt2w`, and drops `nt2w_previous`;
3. deletes Redis's volume (see below);
4. starts the stack (`make up`). The `migrate` job brings the restored schema up to the code's.

A damaged or wrong file stops step 2 with the current database as it was and the rest of the stack stopped: `make up` starts it again. If a restore was ever stopped between the two renames, the next one refuses to start and says so. `nt2w_previous` then holds the database as it was: when `nt2w` is missing, rename it back by hand with `docker compose exec postgres psql -U nt2w -d postgres -c 'ALTER DATABASE nt2w_previous RENAME TO nt2w'`.

**On a new machine:**

1. Clone the same release, and `make install`.
2. `make restore-key KEY_BACKUP=<file>`.
3. Copy the dump to the machine, and `make restore BACKUP=<file>`.

A test rehearses the restore: a seeded database is dumped by the backup service's script, restored by its restore script into an empty database, and compared table by table, schema and rows; the destination's credentials open with the key restored from its key backup (`backend/tests/integration/backups/test_restore.py`).

## Redis is rebuilt, not restored

Redis carries job messages only; every job is a row in PostgreSQL, and every message to send is in the outbox table (spec §17.3, §18.3). After a restore, or when Redis's data is lost or damaged, delete its volume and start the stack:

```sh
make down
docker volume rm "$(docker compose config --format json | jq --raw-output .name)_redis-data"
make up
```

The dispatcher publishes what the outbox holds, and sends again the message of every queued job that has gone unanswered for `NT2W_JOB_REDELIVERY_SECONDS`; jobs that were running when the stack stopped are taken up again when their lease expires. A message for a job that has meanwhile finished does nothing (FR-08). Never restore Redis from an older copy: its messages would not match the database.

## Upgrades, and going back

An upgrade is new code: new images, and perhaps a new schema. Follow `docs/operations/setup.md`, section 10, whose first step takes a dump and notes the current commit. The `migrate` job runs `alembic upgrade head` once, before the API and the workers start.

**Going back to the previous release:**

- *Code only, schema unchanged* (`git diff --stat <previous> <new> -- backend/migrations` shows nothing): `git checkout <previous>` and `make up`.
- *Schema changed:* the previous code cannot run on the newer schema. Check out the previous release, then `make restore BACKUP=<the dump taken before the upgrade>`. Changes made after the upgrade are lost. Alembic's `downgrade` is not used to go back: a downgrade can drop columns and their data, and nothing tests it on a database that holds data.

Until the owner declares a deployment whose data is kept, the whole schema is one migration, edited in place (ADR-0004): a dump made with an older version of `0001_initial` may not restore cleanly under newer code. From the first kept deployment, every schema change is a new migration that the `migrate` job applies on top of a restored older dump, so a dump of any earlier release rolls forward.

## Checking a dump without restoring it

```sh
docker compose run --rm --no-deps backup pg_restore --list /backups/<name>
```

lists what the dump holds; an error means the file is damaged. The restore itself is the full check: it fails, harmlessly, on a damaged file.
