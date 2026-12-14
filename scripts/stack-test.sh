#!/bin/sh
# End-to-end check of the stack (WI-001 C1, C4, C5, C6; WI-025 AC-21, C1 to C5).
#
# Clones the committed tree into a temporary folder, runs `make install` and
# `make up` there as a new developer would, and checks the running stack. Then
# it stops and starts the stack, and restarts PostgreSQL and Redis one at a
# time, and checks that nothing was lost. It removes everything it
# created. It runs under its own Compose project name and port, so a stack
# already running from the working tree is left alone.

set -eu

root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
cookies="$work.cookies"
export COMPOSE_PROJECT_NAME=nt2w-stack-test
export NT2W_PORT=3901
# A throwaway stack: this machine only, though make install opens a new one to the network.
export NT2W_LAN_ACCESS=false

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
# the test signed in with. Only the sign-in writes the cookie jar (it passes
# --cookie-jar); every later call sends that same cookie and never saves a new one.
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

# Add a no-op job and its outbox event, as `enqueue_job` does; the dispatcher publishes it.
queue_noop_job() {
  sql --command="INSERT INTO processing_jobs (id, job_key, stage, status, attempts, fencing_token)
    VALUES ('$1', 'noop:$1', 'noop', 'queued', 0, 0);
    INSERT INTO outbox_events (job_id) VALUES ('$1')" >/dev/null
}

# Whether the no-op jobs' stream in Redis holds a message for the job.
message_in_stream() {
  docker compose exec -T redis sh -c 'REDISCLI_AUTH="$NT2W_REDIS_PASSWORD" redis-cli XRANGE nt2w:jobs:noop - +' |
    grep -q "$1"
}

job_state() {
  sql --command="SELECT status || ' ' || attempts FROM processing_jobs WHERE id = '$1'"
}

# Wait until a job's status and attempts are `expected`, or fail saying where it stopped.
wait_for_job() {
  job=$1 expected=$2 seconds=$3
  deadline=$(($(date +%s) + seconds))
  while [ "$(job_state "$job")" != "$expected" ]; do
    [ "$(date +%s)" -lt "$deadline" ] || fail "job $job is '$(job_state "$job")' after ${seconds}s, not '$expected'"
    sleep 1
  done
}

# What the restart must not lose (AC-21), as the stack-test account reads it
# through the API: who is signed in, their settings and schedule, their
# subscription, a transcript and a summary. Then the seeded video's waiting
# processing job, from the database: the API says "queued" for a video whose
# job is lost too, since discovery would queue it again.
read_back() {
  api /me | jq --compact-output '{username, timezone}'
  api /preferences | jq --compact-output '{timezone, lead_in_seconds}'
  api /schedule | jq --compact-output '{check_times, enabled}'
  api /subscriptions | jq --compact-output '[.items[].channel.youtube_channel_id]'
  api /videos/stReady0001 | jq --compact-output '{processing_state, summary: .summary.text}'
  api /videos/stReady0001/transcript | jq --compact-output '[.segments[] | [.start_ms, .end_ms, .text]]'
  job_state 00000000-0000-4000-8000-0000000025b0
}

expected_read_back='{"username":"stack-test","timezone":"Europe/Lisbon"}
{"timezone":"Europe/Lisbon","lead_in_seconds":7}
{"check_times":["06:30:00"],"enabled":false}
["UCstacktestchannel000000"]
{"processing_state":"ready","summary":"The harbour opens at dawn, and ships wait for the tide."}
[[1200,4800,"The harbour opens at dawn."],[5100,9300,"Ships wait for the tide."]]
queued 0'

# When each long-running service last started: Docker's restart policy or a
# recreated container would change it.
started_at() {
  for service in api frontend dispatcher worker scheduler; do
    printf '%s %s\n' "$service" "$(docker inspect --format '{{.State.StartedAt}}' "$(docker compose ps --quiet "$service")")"
  done
}

# Whether the dispatcher has logged, since the time given, that it could not
# publish to Redis (backend/src/nt2w/jobs/dispatcher.py).
dispatcher_missed_redis() {
  docker compose logs --no-log-prefix --since "$1" dispatcher 2>&1 |
    grep -q -e "Redis did not take a job message" -e "dispatch pass failed"
}

# Whether the scheduler holds a connection to PostgreSQL: its pool keeps the
# one its last successful tick used.
scheduler_connected() {
  address=$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' \
    "$(docker compose ps --quiet scheduler)")
  [ "$(sql --command="SELECT count(*) FROM pg_stat_activity WHERE client_addr = '$address'")" -gt 0 ]
}

echo "Cloning the committed tree into $work"
git clone --quiet --no-hardlinks "$root" "$work"
cd "$work"
run_quietly install
run_quietly up

echo "WI-001 C1: health through the frontend"
health=$(curl --silent --show-error --max-time 10 "http://127.0.0.1:$NT2W_PORT/api/health")
[ "$health" = '{"status":"ok","database":"ok"}' ] || fail "unexpected /api/health response: $health"

echo "WI-006 C9: a cross-site request through the frontend reaches the API's check and is refused"
cross_site=$(curl --silent --max-time 10 --output /dev/null --write-out '%{http_code}' \
  --header 'content-type: application/json' --header 'sec-fetch-site: cross-site' \
  --header 'origin: https://other.example' --data '{"username":"x","password":"x"}' \
  "http://127.0.0.1:$NT2W_PORT/api/auth/login")
[ "$cross_site" = 403 ] || fail "a cross-site sign-in answered $cross_site, not 403"

echo "WI-001 C4: migrate ran to the head revision before the API started"
migrate=$(docker compose ps --all --quiet migrate)
[ "$(docker inspect --format '{{.State.ExitCode}}' "$migrate")" = 0 ] || fail "migrate did not exit 0"
api_waits_for=$(docker compose config --format json | jq --raw-output '.services.api.depends_on.migrate.condition')
[ "$api_waits_for" = service_completed_successfully ] || fail "api does not wait for migrate to succeed"
head=$(cd backend && uv run --locked --quiet alembic heads | cut -d' ' -f1)
current=$(docker compose exec -T postgres psql --username=nt2w --dbname=nt2w --tuples-only --no-align \
  --command='SELECT version_num FROM alembic_version')
[ "$current" = "$head" ] || fail "database is at revision '$current', expected '$head'"

echo "WI-001 C5: only the frontend publishes a port, and only on 127.0.0.1"
published=$(docker compose ps --format json | jq --slurp --raw-output \
  '[.[] | .Service as $service | .Publishers[]? | select(.PublishedPort != 0) | "\($service) \(.URL)"] | .[]')
[ "$published" = "frontend 127.0.0.1" ] || fail "unexpected published ports: $published"

echo "WI-001 C6: pinned images, health checks, non-root users"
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

echo "WI-025 C2, C3: a job waits in Redis, and another is left running, when the stack stops"
queued_job=00000000-0000-4000-8000-0000000025b1
running_job=00000000-0000-4000-8000-0000000025b2
docker compose stop worker >/dev/null 2>&1 || fail "could not stop the worker"
queue_noop_job "$queued_job"
wait_until "the queued job's message in Redis" 30 message_in_stream "$queued_job"
# Without the dispatcher, the job below stays running until the stack stops,
# as a worker that was killed or lost its power leaves it. Its lease has
# already expired, so that the test does not wait the 120 seconds of a real one.
docker compose stop dispatcher >/dev/null 2>&1 || fail "could not stop the dispatcher"
sql --command="INSERT INTO processing_jobs (id, job_key, stage, status, attempts, fencing_token,
    claimed_at, heartbeat_at, lease_expires_at)
  VALUES ('$running_job', 'noop:$running_job', 'noop', 'running', 1, 1,
    now() - interval '3 minutes', now() - interval '3 minutes', now() - interval '1 minute');
  INSERT INTO outbox_events (job_id, published_at) VALUES ('$running_job', now() - interval '3 minutes')" >/dev/null

echo "WI-025 AC-21, C1: make down and make up keep the account, its session, settings and content"
run_quietly down
run_quietly up
[ "$(read_back)" = "$expected_read_back" ] || fail "after make down and make up, the API read back:
$(read_back)"

echo "WI-025 C2: the job that waited in Redis is done, after one attempt"
wait_for_job "$queued_job" "succeeded 1" 60
echo "WI-025 C3: the job left running is reclaimed and done; the lost attempt counts"
# The reclaimed job first waits its retry delay: up to NT2W_JOB_RETRY_BASE_SECONDS (60).
wait_for_job "$running_job" "succeeded 2" 120

echo "WI-025 C4: PostgreSQL restarted alone; the services recover and no one is signed out"
started_before=$(started_at)
docker compose restart postgres >/dev/null 2>&1 || fail "could not restart postgres"
wait_until "PostgreSQL to accept connections again" 60 \
  docker compose exec -T postgres pg_isready --username=nt2w --dbname=nt2w
# Once, without retrying: the API's pooled connections died with PostgreSQL,
# and the first request after it is back must not fail on one of them.
[ "$(read_back)" = "$expected_read_back" ] || fail "after PostgreSQL restarted, the API read back:
$(read_back)"
after_postgres_job=00000000-0000-4000-8000-0000000025b3
queue_noop_job "$after_postgres_job"
wait_for_job "$after_postgres_job" "succeeded 1" 60

echo "WI-025 C5: Redis stopped and started alone; a job queued while it was away is done"
redis_stopped_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)
docker compose stop redis >/dev/null 2>&1 || fail "could not stop redis"
during_redis_outage_job=00000000-0000-4000-8000-0000000025b4
queue_noop_job "$during_redis_outage_job"
wait_until "the dispatcher to fail to publish while Redis is away" 30 dispatcher_missed_redis "$redis_stopped_at"
[ "$(sql --command="SELECT published_at IS NULL FROM outbox_events WHERE job_id = '$during_redis_outage_job'")" = t ] ||
  fail "the job's outbox event is marked published while Redis was away"
docker compose start redis >/dev/null 2>&1 || fail "could not start redis"
wait_for_job "$during_redis_outage_job" "succeeded 1" 60

echo "WI-025 C4, C5: the scheduler ticks again, and no service was restarted to recover"
# The scheduler is not otherwise exercised: its next tick (one a minute) must reconnect.
wait_until "the scheduler to connect to PostgreSQL again" 90 scheduler_connected
started_after=$(started_at)
[ "$started_after" = "$started_before" ] || fail "a service was restarted. Before:
$started_before
After:
$started_after"

echo "stack-test passed"
