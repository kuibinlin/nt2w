#!/bin/sh
# Replaces NT2W's database with a backup (WI-027, ADR-0023).
#
#   nt2w-restore FILE   a dump nt2w-backup made
#   nt2w-restore        the same, read from standard input
#
# The database replaced is the one PGDATABASE names, on the server libpq's
# variables name. The dump is restored into a new database first, and only
# when that has worked does the new one take the current one's place: a
# damaged or wrong file leaves the current database as it was. The swap is two
# renames, then the old database is dropped, so at no moment is the data in no
# database. Nothing may be connected meanwhile (make restore stops the stack).
# The migrate job brings the restored schema up to date when the stack starts.
set -eu

target=${PGDATABASE:?PGDATABASE must name the database to replace}
staging="${target}_restoring"
previous="${target}_previous"

on_server() {
  # Warnings only: not "does not exist, skipping" for the usual first restore.
  PGOPTIONS="-c client_min_messages=warning" \
    psql --no-psqlrc --quiet --set=ON_ERROR_STOP=1 --dbname=postgres --command="$1"
}

exists() {
  [ -n "$(psql --no-psqlrc --dbname=postgres --tuples-only --no-align \
    --set=name="$1" <<'SQL'
SELECT 1 FROM pg_database WHERE datname = :'name';
SQL
  )" ]
}

if exists "$previous"; then
  echo "nt2w-restore: $previous exists: an earlier restore stopped between its two renames." >&2
  echo "It holds the database as it was before that restore. If $target is missing, rename" >&2
  echo "$previous back to $target; once $target is right, drop $previous. Then restore again." >&2
  exit 1
fi

# Left over from a restore that was interrupted before its swap: never the only copy.
on_server "DROP DATABASE IF EXISTS \"$staging\" WITH (FORCE)"
# template0: pg_restore expects a database with nothing in it.
on_server "CREATE DATABASE \"$staging\" TEMPLATE template0"

# --no-owner: the restored tables belong to this server's user, whatever the
# user was called where the dump was made.
if ! pg_restore --exit-on-error --no-owner --dbname="$staging" ${1:+"$1"}; then
  on_server "DROP DATABASE \"$staging\""
  echo "nt2w-restore: the backup could not be restored; the database $target is unchanged" >&2
  exit 1
fi

if exists "$target"; then
  on_server "ALTER DATABASE \"$target\" RENAME TO \"$previous\""
fi
on_server "ALTER DATABASE \"$staging\" RENAME TO \"$target\""
on_server "DROP DATABASE IF EXISTS \"$previous\""
echo "Restored the database $target from ${1:-standard input}"
