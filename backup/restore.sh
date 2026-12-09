#!/bin/sh
# Replaces NT2W's database with a backup (WI-027, ADR-0023).
#
#   nt2w-restore FILE   a dump nt2w-backup made
#   nt2w-restore        the same, read from standard input
#
# The database replaced is the one PGDATABASE names, on the server libpq's
# variables name. The dump is restored into a new database first, and only
# when that has worked is the current one dropped and the new one renamed in
# its place: a damaged or wrong file leaves the current database as it was.
# Nothing may be using the database meanwhile (make restore stops the stack).
# The migrate job brings the restored schema up to date when the stack starts.
set -eu

target=${PGDATABASE:?PGDATABASE must name the database to replace}
staging="${target}_restoring"

on_server() {
  # Warnings only: not "does not exist, skipping" for the usual first restore.
  PGOPTIONS="-c client_min_messages=warning" \
    psql --no-psqlrc --quiet --set=ON_ERROR_STOP=1 --dbname=postgres --command="$1"
}

# Left over from a restore that was interrupted.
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

on_server "DROP DATABASE IF EXISTS \"$target\" WITH (FORCE)"
on_server "ALTER DATABASE \"$staging\" RENAME TO \"$target\""
echo "Restored the database $target from ${1:-standard input}"
