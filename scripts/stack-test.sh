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
  rm -rf "$work" "$work.log"
}
trap clean_up EXIT

fail() {
  echo "stack-test FAILED: $1" >&2
  exit 1
}

# Run a make target quietly; on failure show the end of its output.
run_quietly() {
  if ! make "$1" >"$work.log" 2>&1; then
    tail -n 40 "$work.log" >&2
    fail "make $1"
  fi
}

echo "Cloning the committed tree into $work"
git clone --quiet --no-hardlinks "$root" "$work"
cd "$work"
run_quietly install
run_quietly up

echo "C1: health through the frontend"
health=$(curl --silent --show-error --max-time 10 "http://127.0.0.1:$N2WATCH_PORT/api/health")
[ "$health" = '{"status":"ok","database":"ok"}' ] || fail "unexpected /api/health response: $health"

echo "WI-006 C9: a cross-site request through the frontend reaches the API's check and is refused"
cross_site=$(curl --silent --max-time 10 --output /dev/null --write-out '%{http_code}' \
  --header 'content-type: application/json' --header 'sec-fetch-site: cross-site' \
  --header 'origin: https://other.example' --data '{"username":"x","password":"x"}' \
  "http://127.0.0.1:$N2WATCH_PORT/api/auth/login")
[ "$cross_site" = 403 ] || fail "a cross-site sign-in answered $cross_site, not 403"

echo "C4: migrate ran to the head revision before the API started"
migrate=$(docker compose ps --all --quiet migrate)
[ "$(docker inspect --format '{{.State.ExitCode}}' "$migrate")" = 0 ] || fail "migrate did not exit 0"
api_waits_for=$(docker compose config --format json | jq --raw-output '.services.api.depends_on.migrate.condition')
[ "$api_waits_for" = service_completed_successfully ] || fail "api does not wait for migrate to succeed"
head=$(cd backend && uv run --locked --quiet alembic heads | cut -d' ' -f1)
current=$(docker compose exec -T postgres psql --username=n2watch --dbname=n2watch --tuples-only --no-align \
  --command='SELECT version_num FROM alembic_version')
[ "$current" = "$head" ] || fail "database is at revision '$current', expected '$head'"

echo "C5: only the frontend publishes a port, and only on 127.0.0.1"
published=$(docker compose ps --format json | jq --slurp --raw-output \
  '[.[] | .Service as $service | .Publishers[]? | select(.PublishedPort != 0) | "\($service) \(.URL)"] | .[]')
[ "$published" = "frontend 127.0.0.1" ] || fail "unexpected published ports: $published"

echo "C6: pinned images, health checks, non-root users"
# The services behind the asr and ollama profiles are checked too, without being built.
unpinned=$(docker compose --profile asr --profile ollama config --format json | jq --raw-output \
  '.services | to_entries[] | select(.value.build == null and (.value.image | test("@sha256:[0-9a-f]{64}$") | not)) | .key')
[ -z "$unpinned" ] || fail "images not pinned by digest: $unpinned"
unpinned_bases=$(grep -h '^FROM ' backend/Dockerfile frontend/Dockerfile | grep -v '@sha256:' || true)
[ -z "$unpinned_bases" ] || fail "base images not pinned by digest: $unpinned_bases"
unchecked=$(docker compose --profile asr --profile ollama config --format json | jq --raw-output \
  '.services | to_entries[] | select(.key != "migrate" and .value.healthcheck == null) | .key')
[ -z "$unchecked" ] || fail "services without a health check: $unchecked"
for service in api frontend redis dispatcher worker scheduler; do
  [ "$(docker compose exec -T "$service" id -u)" != 0 ] || fail "$service runs as root"
done

echo "stack-test passed"
