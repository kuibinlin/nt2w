#!/bin/sh
# Replaces the stack's database with a backup (WI-027; docs/operations/backup-and-restore.md).
#
#   scripts/restore.sh FILE      (make restore BACKUP=FILE)
#
# FILE is a dump on this machine, or the name of one in the backup folder (the
# backups volume, or NT2W_BACKUP_FOLDER). After a confirmation the stack is
# stopped and nt2w-restore, in the backup service's image, restores the dump;
# if it cannot, the database is left as it was. Redis's volume is then
# deleted: Redis holds no truth, and the dispatcher sends every queued job again
# from PostgreSQL. Last the stack starts, and its migrate job brings the
# restored schema up to the code's.
set -eu

restore_failed() {
  echo "The restore did not finish; nt2w-restore says above what became of the database." >&2
  echo "The rest of the stack is stopped: make up starts it again." >&2
  exit 1
}

backup=${1:?Usage: scripts/restore.sh FILE}
if [ -f "$backup" ]; then
  described="the file $backup"
elif [ "${backup#*/}" != "$backup" ]; then
  echo "No file $backup" >&2
  exit 1
else
  described="$backup in the backup folder"
fi

printf 'This replaces the database with %s; whatever changed since that backup is lost.\nType restore to go on: ' "$described"
read -r answer
if [ "$answer" != restore ]; then
  echo "Nothing was changed."
  exit 1
fi

make down
docker compose up --detach --wait postgres
if [ -f "$backup" ]; then
  docker compose run --rm --no-deps -T backup nt2w-restore <"$backup" || restore_failed
else
  docker compose run --rm --no-deps backup nt2w-restore "/backups/$backup" || restore_failed
fi

redis_volume="$(docker compose config --format json | jq --raw-output .name)_redis-data"
if docker volume inspect "$redis_volume" >/dev/null 2>&1; then
  docker volume rm "$redis_volume"
fi
make up
