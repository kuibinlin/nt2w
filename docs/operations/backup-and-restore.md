# Backup and restore

How an operator keeps NT2W's data safe and gets it back (spec §12, §17.8, §18.5; WI-027, ADR-0023). Commands run from the repository's folder on the host.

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

The `backup` service starts with the stack. Whenever the newest dump is older than `NT2W_BACKUP_INTERVAL_HOURS` (24), it takes one: a `pg_dump` in custom format, named by its UTC time, such as `nt2w-20261209T030000Z.dump`. It then keeps the newest `NT2W_BACKUP_KEEP` (7) and removes older ones; other files in the folder are left alone. After a failure it tries again in 15 minutes. A stack that was stopped for longer than the interval backs up as soon as it starts.

- **Where.** By default a Docker volume, `<project>_backups`. To use a folder on the host, set `NT2W_BACKUP_FOLDER` in `.env` to its full path. The service runs as user 999, so on Linux: `sudo mkdir -p /srv/nt2w-backups && sudo chown 999:999 /srv/nt2w-backups && sudo chmod 700 /srv/nt2w-backups`. Dumps are written readable by that user only.
- **Now.** `make backup` takes one at once and prints its name.
- **Look.** `docker compose logs backup` shows each backup, its size and the next one's time. `docker compose exec backup ls -l /backups` lists the dumps.
- **Off the machine.** A dump on the same disk does not survive the disk. Copy dumps elsewhere with your own tool, from the host folder, or from the volume with `docker compose cp backup:/backups/<name> <destination>`. Encrypt them where they go.
- **Is it working?** Each backup, successful or not, is recorded in the `backup_runs` table with its time, size and a short reason when it failed. The alert check (ADR-0021, WI-026) reads it and tells administrators when the last backup failed or is too old. A backup that cannot reach the database cannot be recorded, which is why the age of the last success is checked too.

The dump's tools are those of the PostgreSQL image the database runs (`backup/Dockerfile` starts from the same image and digest), so they always match the server.

## The notification key

`NT2W_NOTIFICATION_KEY` encrypts each destination's credentials in the database. Without the key, a restored database's destinations cannot be used: each user would have to enter them again. Back it up once, after `make install`, and again only if you change it:

```sh
make backup-key KEY_BACKUP=/path/apart/from/the/dumps/nt2w-notification-key.enc
```

It asks for a passphrase twice and writes the key encrypted with it (AES-256, the key derived with PBKDF2, 600,000 rounds, by `openssl enc`), readable by you only. It refuses to overwrite a file. Neither the key nor the passphrase is printed. Keep the file and the passphrase apart from the dumps, for example the file in a password manager or on another medium, and the passphrase in your head or a different place.

To put it back, on the same machine or after `make install` on a new one:

```sh
make restore-key KEY_BACKUP=/path/to/nt2w-notification-key.enc
```

It asks for the passphrase and replaces the `NT2W_NOTIFICATION_KEY` line of `.env`; a wrong passphrase changes nothing. When `.env` holds another key, as it does after `make install`, it asks you to type `replace` first: on a machine in use, that other key may be the only one that opens its destinations, so back it up with `make backup-key` before replacing it. Start or restart the stack (`make up`) for the services to use it. For a run with no one at the terminal, either command takes the passphrase from the variable `NT2W_KEY_BACKUP_PASSPHRASE`.

## Restore

```sh
make restore BACKUP=nt2w-20261209T030000Z.dump      # a dump in the backup folder
make restore BACKUP=/path/to/nt2w-20261209T030000Z.dump   # a file on this machine
```

It asks you to type `restore`, then:

1. stops the stack (`make down`) and starts PostgreSQL alone;
2. restores the dump into a new database, `nt2w_restoring`, and only when that has worked renames the current `nt2w` to `nt2w_previous`, the new one to `nt2w`, and drops `nt2w_previous`. A damaged or wrong file stops here with the current database as it was, and the rest of the stack stopped: `make up` starts it again. If a restore was ever stopped between the two renames, the next one refuses to start and says so: `nt2w_previous` then holds the database as it was, and is renamed back by hand (`docker compose exec postgres psql -U nt2w -d postgres -c 'ALTER DATABASE nt2w_previous RENAME TO nt2w'` when `nt2w` is missing);
3. deletes Redis's volume (see below);
4. starts the stack (`make up`). The `migrate` job brings the restored schema up to the code's.

Everything that changed after the dump was taken is lost. If the current database holds anything you might want, run `make backup` first.

On a new machine: clone the same release, `make install`, `make restore-key KEY_BACKUP=<file>`, copy the dump to the machine, then `make restore BACKUP=<file>`.

The restore has been rehearsed by a test: a seeded database is dumped by the backup service's script, restored by its restore script into an empty database, and compared table by table, schema and rows; the destination's credentials open with the key restored from its key backup (`backend/tests/integration/backups/test_restore.py`).

## Redis is rebuilt, not restored

Redis carries job messages only; every job is a row in PostgreSQL, and every message to send is in the outbox table (spec §17.3, §18.3). After a restore, or when Redis's data is lost or damaged, delete its volume and start the stack:

```sh
make down
docker volume rm "$(docker compose config --format json | jq --raw-output .name)_redis-data"
make up
```

The dispatcher publishes what the outbox holds, and sends again the message of every queued job that has gone unanswered for `NT2W_JOB_REDELIVERY_SECONDS`; jobs that were running when the stack stopped are taken up again when their lease expires. A message for a job that has meanwhile finished does nothing (FR-08). Never restore Redis from an older copy: its messages would not match the database.

## Upgrades, and going back

An upgrade is new code: new images, and perhaps a new schema.

1. `make backup`, and note the dump's name and the current commit (`git rev-parse --short HEAD`).
2. Get the new release (`git pull` or `git checkout <tag>`), then `make up`. It rebuilds the images; the `migrate` job runs `alembic upgrade head` once, before the API and the workers start. If the migration fails, nothing new starts: `docker compose logs migrate` says why.

**Going back to the previous release:**

- *Code only, schema unchanged* (`git diff --stat <previous> <new> -- backend/migrations` shows nothing): `git checkout <previous>` and `make up`.
- *Schema changed:* the previous code cannot run on the newer schema. Check out the previous release, then `make restore BACKUP=<the dump taken in step 1>`. Changes made after the upgrade are lost. Alembic's `downgrade` is not used to go back: a downgrade can drop columns and their data, and nothing tests it on a database that holds data.

Until the owner declares a deployment whose data is kept, the whole schema is one migration, edited in place (ADR-0004): a dump made with an older version of `0001_initial` may not restore cleanly under newer code. From the first kept deployment, every schema change is a new migration that the `migrate` job applies on top of a restored older dump, so a dump of any earlier release rolls forward.

## Checking a dump without restoring it

```sh
docker compose run --rm --no-deps backup pg_restore --list /backups/<name>
```

lists what the dump holds; an error means the file is damaged. The restore itself is the full check: it fails, harmlessly, on a damaged file.
