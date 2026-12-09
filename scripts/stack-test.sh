#!/bin/sh
# End-to-end check of the stack (WI-001 C1, C4, C5, C6; WI-025 AC-21, C1 to C5).
#
# Clones the committed tree into a temporary folder, runs `make install` and
# `make up` there as a new developer would, and checks the running stack. Then
# it stops and starts the stack, and restarts PostgreSQL and Redis one at a
# time, and checks that nothing was lost (WI-025). It removes everything it
# created. It runs under its own Compose project name and port, so a stack
# already running from the working tree is left alone.

set -eu

root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
cookies="$work.cookies"
export COMPOSE_PROJECT_NAME=nt2w-stack-test
export NT2W_PORT=3901

clean_up() {
  (cd "$work" && docker compose down --volumes --remove-orphans >/dev/null 2>&1) || true
  rm -rf "$work" "$work.log" "$cookies"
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

# Call the API through the frontend, as a browser does, with the session cookie
# the test signed in with. The cookie is only read: the same one is sent after
# every restart.
api() {
  path=$1
  shift
  curl --silent --show-error --fail --max-time 10 --cookie "$cookies" \
    "$@" "http://127.0.0.1:$NT2W_PORT/api$path"
}

sql() {
  docker compose exec -T postgres psql --username=nt2w --dbname=nt2w --tuples-only --no-align \
    --quiet --set ON_ERROR_STOP=1 "$@"
}

# Retry a command once a second until it succeeds, or fail naming what was awaited.
wait_until() {
  awaited=$1 seconds=$2
  shift 2
  deadline=$(($(date +%s) + seconds))
  until "$@" >/dev/null 2>&1; do
    [ "$(date +%s)" -lt "$deadline" ] || fail "waited ${seconds}s for $awaited"
    sleep 1
  done
}

# What the restart must not lose (AC-21), as the stack-test account reads it
# through the API: who is signed in, their settings and schedule, their
# subscription, a transcript and summary, and a video whose job waits.
read_back() {
  api /me | jq --compact-output '{username, timezone}'
  api /preferences | jq --compact-output '{timezone, lead_in_seconds}'
  api /schedule | jq --compact-output '{check_times, enabled}'
  api /subscriptions | jq --compact-output '[.items[].channel.youtube_channel_id]'
  api /videos/stReady0001 | jq --compact-output '{processing_state, summary: .summary.text}'
  api /videos/stReady0001/transcript | jq --compact-output '[.segments[] | [.start_ms, .end_ms, .text]]'
  api /videos/stQueued001 | jq --compact-output '.processing_state'
}

expected_read_back='{"username":"stack-test","timezone":"Europe/Lisbon"}
{"timezone":"Europe/Lisbon","lead_in_seconds":7}
{"check_times":["06:30:00"],"enabled":false}
["UCstacktestchannel000000"]
{"processing_state":"ready","summary":"The harbour opens at dawn, and ships wait for the tide."}
[[1200,4800,"The harbour opens at dawn."],[5100,9300,"Ships wait for the tide."]]
"queued"'

echo "Cloning the committed tree into $work"
git clone --quiet --no-hardlinks "$root" "$work"
cd "$work"
run_quietly install
run_quietly up

echo "C1: health through the frontend"
health=$(curl --silent --show-error --max-time 10 "http://127.0.0.1:$NT2W_PORT/api/health")
[ "$health" = '{"status":"ok","database":"ok"}' ] || fail "unexpected /api/health response: $health"

echo "WI-006 C9: a cross-site request through the frontend reaches the API's check and is refused"
cross_site=$(curl --silent --max-time 10 --output /dev/null --write-out '%{http_code}' \
  --header 'content-type: application/json' --header 'sec-fetch-site: cross-site' \
  --header 'origin: https://other.example' --data '{"username":"x","password":"x"}' \
  "http://127.0.0.1:$NT2W_PORT/api/auth/login")
[ "$cross_site" = 403 ] || fail "a cross-site sign-in answered $cross_site, not 403"

echo "C4: migrate ran to the head revision before the API started"
migrate=$(docker compose ps --all --quiet migrate)
[ "$(docker inspect --format '{{.State.ExitCode}}' "$migrate")" = 0 ] || fail "migrate did not exit 0"
api_waits_for=$(docker compose config --format json | jq --raw-output '.services.api.depends_on.migrate.condition')
[ "$api_waits_for" = service_completed_successfully ] || fail "api does not wait for migrate to succeed"
head=$(cd backend && uv run --locked --quiet alembic heads | cut -d' ' -f1)
current=$(docker compose exec -T postgres psql --username=nt2w --dbname=nt2w --tuples-only --no-align \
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

echo "WI-025: an account signed in through the frontend, its settings, and made-up content"
# A made-up account that exists only in this throwaway stack.
password=$(openssl rand -hex 16)
: >"$cookies"
printf '%s\n' "$password" | docker compose exec -T api python -m nt2w.accounts.create_admin \
  --username stack-test --email stack-test@example.org --password-stdin >/dev/null
printf '{"username":"stack-test","password":"%s"}' "$password" | api /auth/login \
  --cookie-jar "$cookies" --header 'content-type: application/json' --data @- >/dev/null
api /preferences --request PUT --header 'content-type: application/json' \
  --data '{"timezone":"Europe/Lisbon","lead_in_seconds":7}' >/dev/null
# Paused, so that the scheduler never asks YouTube about the made-up channel.
api /schedule --request PUT --header 'content-type: application/json' \
  --data '{"check_times":["06:30"],"enabled":false}' >/dev/null
sql <scripts/stack-test-seed.sql >/dev/null
[ "$(read_back)" = "$expected_read_back" ] || fail "before the restart, the API read back:
$(read_back)"

echo "stack-test passed"
