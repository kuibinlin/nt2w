#!/bin/sh
# End-to-end check of the stack (WI-001 C1, C4, C5, C6).
#
# Clones the committed tree into a temporary folder, runs `make install` and
# `make up` there as a new developer would, checks the running stack, and
# removes everything it created. It runs under its own Compose project name and
# port, so a stack already running from the working tree is left alone.

set -eu

root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
export COMPOSE_PROJECT_NAME=n2watch-stack-test
export N2WATCH_PORT=3901

clean_up() {
  (cd "$work" && docker compose down --volumes --remove-orphans >/dev/null 2>&1) || true
  rm -rf "$work"
}
trap clean_up EXIT

fail() {
  echo "stack-test FAILED: $1" >&2
  exit 1
}

echo "Cloning the committed tree into $work"
git clone --quiet --no-hardlinks "$root" "$work"
cd "$work"
make install >/dev/null 2>&1
make up >/dev/null 2>&1 || fail "make up did not bring every service to healthy"

echo "C1: health through the frontend"
health=$(curl --silent --show-error --max-time 10 "http://127.0.0.1:$N2WATCH_PORT/api/health")
[ "$health" = '{"status":"ok","database":"ok"}' ] || fail "unexpected /api/health response: $health"

echo "C4: migrate ran to the head revision before the API started"
migrate=$(docker compose ps --all --quiet migrate)
api=$(docker compose ps --quiet api)
[ "$(docker inspect --format '{{.State.ExitCode}}' "$migrate")" = 0 ] || fail "migrate did not exit 0"
migrate_finished=$(docker inspect --format '{{.State.FinishedAt}}' "$migrate")
api_started=$(docker inspect --format '{{.State.StartedAt}}' "$api")
[ "$migrate_finished" \< "$api_started" ] || fail "api started ($api_started) before migrate finished ($migrate_finished)"
head=$(cd backend && uv run --locked --quiet alembic heads | cut -d' ' -f1)
current=$(docker compose exec -T postgres psql --username=n2watch --dbname=n2watch --tuples-only --no-align \
  --command='SELECT version_num FROM alembic_version')
[ "$current" = "$head" ] || fail "database is at revision '$current', expected '$head'"

echo "C5: only the frontend publishes a port, and only on 127.0.0.1"
published=$(docker compose ps --format json | jq --slurp --raw-output \
  '[.[] | .Service as $service | .Publishers[]? | select(.PublishedPort != 0) | "\($service) \(.URL)"] | .[]')
[ "$published" = "frontend 127.0.0.1" ] || fail "unexpected published ports: $published"

echo "C6: pinned images, health checks, non-root users"
unpinned=$(docker compose config --format json | jq --raw-output \
  '.services | to_entries[] | select(.value.build == null and (.value.image | test("@sha256:[0-9a-f]{64}$") | not)) | .key')
[ -z "$unpinned" ] || fail "images not pinned by digest: $unpinned"
unpinned_bases=$(grep -h '^FROM ' backend/Dockerfile frontend/Dockerfile | grep -v '@sha256:' || true)
[ -z "$unpinned_bases" ] || fail "base images not pinned by digest: $unpinned_bases"
unchecked=$(docker compose config --format json | jq --raw-output \
  '.services | to_entries[] | select(.key != "migrate" and .value.healthcheck == null) | .key')
[ -z "$unchecked" ] || fail "services without a health check: $unchecked"
for service in api frontend; do
  [ "$(docker compose exec -T "$service" id -u)" != 0 ] || fail "$service runs as root"
done

echo "stack-test passed"
