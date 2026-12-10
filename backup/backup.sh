#!/bin/sh
# Backs up NT2W's database (ADR-0023).
#
#   nt2w-backup once       take one backup now
#   nt2w-backup schedule   take one whenever the newest is older than the
#                          interval; the backup service's command
#
# The database is the one libpq's variables name (PGHOST, PGUSER, PGPASSWORD,
# PGDATABASE). A backup is a custom-format pg_dump, /backups/nt2w-<UTC time>.dump,
# written under a hidden temporary name and renamed once complete: a file with
# a final name is always a whole dump. After a backup only the newest
# NT2W_BACKUP_KEEP dumps are kept; other files in the folder are left alone.
#
# Each outcome becomes a row of backup_runs, which the alert check reads
# (nt2w.backups.latest_backup). Nothing secret is recorded or printed;
# pg_dump's own messages go to the service's log. A backup that cannot reach
# the database cannot be recorded either; the alert then sees the age of the
# last success.
set -eu
# A dump holds every account: readable by this user only, in a host folder too.
umask 077

BACKUP_FOLDER=/backups
# After a failed backup, the schedule tries again this much later.
RETRY_SECONDS=900

# Stop, naming the variable, unless $2 is a whole number from $3 to $4.
require_number() {
  name=$1 value=$2 lowest=$3 highest=$4
  case $value in
    # Five digits or more is out of range anyway, and a very long one would
    # make the comparisons below fail as errors rather than as false.
    '' | *[!0-9]* | 0?* | ?????*) is_number=false ;;
    *) is_number=true ;;
  esac
  if [ "$is_number" = false ] || [ "$value" -lt "$lowest" ] || [ "$value" -gt "$highest" ]; then
    echo "nt2w-backup: $name must be a whole number from $lowest to $highest" >&2
    exit 2
  fi
}

utc_time() {  # seconds since 1970 → 2026-12-09T03:00:00Z
  date -u -d "@$1" +%Y-%m-%dT%H:%M:%SZ
}

# Record one backup's outcome: succeeded (true/false), file name, size, failure.
# psql quotes each value itself (:'name'), so no text is pasted into the SQL.
record() {
  psql --no-psqlrc --quiet --set=ON_ERROR_STOP=1 \
    --set=started_at="$started_at" --set=finished_at="$(utc_time "$(date +%s)")" \
    --set=succeeded="$1" --set=file_name="$2" --set=size_bytes="$3" --set=failure="$4" <<'SQL'
INSERT INTO backup_runs (started_at, finished_at, succeeded, file_name, size_bytes, failure)
VALUES (:'started_at', :'finished_at', :'succeeded',
        NULLIF(:'file_name', ''), NULLIF(:'size_bytes', '')::bigint, NULLIF(:'failure', ''));
SQL
}

# The dumps this service made, oldest first: their names are their UTC times.
# Only that form, so that an operator's own nt2w-before-upgrade.dump is never
# counted, timed from or removed.
dumps_oldest_first() {
  find "$BACKUP_FOLDER" -maxdepth 1 -type f \
    -name 'nt2w-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]T[0-9][0-9][0-9][0-9][0-9][0-9]Z.dump' |
    sort
}

# Take one backup, record it and remove the dumps beyond the kept count.
# Called only as a condition (`if back_up`), where `set -e` does not apply, so
# every step that can fail is checked here.
back_up() {
  now=$(date +%s)
  started_at=$(utc_time "$now")
  name="nt2w-$(date -u -d "@$now" +%Y%m%dT%H%M%SZ).dump"
  partial="$BACKUP_FOLDER/.$name.partial"
  failure=
  if [ -e "$BACKUP_FOLDER/$name" ]; then
    failure="a backup named $name already exists"
  elif ! pg_dump --format=custom --file="$partial"; then
    failure="pg_dump failed; see the backup service's log"
  elif ! mv "$partial" "$BACKUP_FOLDER/$name"; then
    failure="the finished dump could not be renamed; see the backup service's log"
  fi
  if [ -n "$failure" ]; then
    rm -f "$partial"
    echo "Backup failed: $failure" >&2
    record false '' '' "$failure" || echo "The failure could not be recorded" >&2
    return 1
  fi

  size_bytes=$(stat -c %s "$BACKUP_FOLDER/$name")
  if ! record true "$name" "$size_bytes" ''; then
    echo "Backed up to $name, but the backup could not be recorded" >&2
    return 1
  fi
  echo "Backed up to $name ($size_bytes bytes)"
  dumps_oldest_first | head -n "-$keep" | while read -r old_dump; do
    rm -f "$old_dump" && echo "Removed ${old_dump##*/}, beyond the newest $keep"
  done
}

# Seconds until the next backup is due: 0 or less when it is due now.
seconds_until_due() {
  newest=$(dumps_oldest_first | tail -n 1)
  if [ -z "$newest" ]; then
    echo 0
    return
  fi
  echo $(($(stat -c %Y "$newest") + interval_hours * 3600 - $(date +%s)))
}

schedule() {
  # Stop when Docker asks: at once while waiting, or once a dump being written
  # has finished, which the shell waits for. A dump that outlasts the stop's
  # grace period is killed with the shell, and its partial file is left
  # behind for the sweep below, at the next start.
  trap 'exit 0' TERM INT
  find "$BACKUP_FOLDER" -maxdepth 1 -type f -name '.nt2w-*.dump.partial' -delete
  echo "Backing up every $interval_hours hours, keeping the newest $keep"
  while :; do
    wait_seconds=$(seconds_until_due)
    if [ "$wait_seconds" -le 0 ]; then
      if back_up; then
        continue
      fi
      wait_seconds=$RETRY_SECONDS
    fi
    echo "Next backup at $(utc_time $(($(date +%s) + wait_seconds)))"
    # In the background, so that the trap runs as soon as a signal comes.
    sleep "$wait_seconds" &
    wait $!
  done
}

interval_hours=${NT2W_BACKUP_INTERVAL_HOURS:-24}
keep=${NT2W_BACKUP_KEEP:-7}
require_number NT2W_BACKUP_INTERVAL_HOURS "$interval_hours" 1 720
require_number NT2W_BACKUP_KEEP "$keep" 1 1000

partial=
trap 'if [ -n "$partial" ]; then rm -f "$partial"; fi' EXIT

case ${1:-} in
  once)
    if back_up; then exit 0; else exit 1; fi
    ;;
  schedule) schedule ;;
  *)
    echo "Usage: nt2w-backup once | schedule" >&2
    exit 2
    ;;
esac
