#!/usr/bin/env bash
# The load test on synthetic data: `make load-test`.
#
# Starts a stack of its own from the working tree (compose project
# nt2w-load-test, port 3906, throwaway passwords), runs
# backend/tests/performance/load_measurement.py in a container of the
# backend's image on that stack's network, and removes the stack and its
# volumes however the run ends. The report is printed and kept in
# .local/load-test-<UTC time>.md. Not part of make check or CI: it takes
# several minutes and measures this machine, not a property of the code.
# Nothing here reaches YouTube or any other outside service.

set -eu
set -o pipefail  # the harness's exit status, not tee's (bash, not every sh, has it)

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"

export COMPOSE_PROJECT_NAME=nt2w-load-test
# The default stack, whatever the operator's .env adds (no Ollama, no ports
# opened for the native transcription worker).
export COMPOSE_FILE=compose.yaml COMPOSE_PROFILES=
export NT2W_PORT=3906
export NT2W_POSTGRES_PASSWORD NT2W_REDIS_PASSWORD NT2W_NOTIFICATION_KEY
NT2W_POSTGRES_PASSWORD=$(openssl rand -hex 24)
NT2W_REDIS_PASSWORD=$(openssl rand -hex 24)
NT2W_NOTIFICATION_KEY=$(openssl rand -base64 32 | tr '+/' '-_')
NT2W_DATABASE_URL="postgresql+psycopg://nt2w:${NT2W_POSTGRES_PASSWORD}@postgres:5432/nt2w"
# The harness reaches the frontend over plain HTTP, at http://frontend:3000.
export NT2W_SESSION_COOKIE_SECURE=false
export NT2W_DATABASE_URL  # for the harness, which seeds and reads the database directly
# The test measures what the instance can serve, so the per-account search
# limit (60 a minute by default) is raised to its highest: each client searches
# without pause. Sign-in is not limited per client without a trusted proxy.
export NT2W_SEARCH_ACCOUNT_LIMIT=10000
# Summaries switched off (ADR-0028): the seeded summary jobs wait, untouched,
# instead of the worker asking a model server that this stack does not run.
export NT2W_SUMMARY_MODEL=

# Not the operator's .env: every setting at its default but those set above, so
# that nothing in it (a summary model on a server elsewhere, say) turns on a
# stage that reaches outside or changes what is measured.
compose() {
  docker compose --env-file /dev/null "$@"
}

clean_up() {
  compose down --volumes --remove-orphans >/dev/null 2>&1 || true
}
trap clean_up EXIT

echo "Starting a stack of its own ($COMPOSE_PROJECT_NAME)"
# Everything but the scheduler, whose checks would queue discovery jobs that
# ask YouTube about made-up channels. The worker runs the burst's no-op jobs;
# with summaries switched off, it leaves the seeded summary jobs waiting.
if ! compose up --build --detach --wait frontend api dispatcher worker >/dev/null 2>&1; then
  compose logs --tail 40 >&2
  echo "load-test FAILED: the stack did not start" >&2
  exit 1
fi

mkdir -p .local
report=".local/load-test-$(date -u +%Y%m%dT%H%M%SZ).md"
echo "Seeding and measuring; this takes several minutes. Report: $report"
docker run --rm --network "${COMPOSE_PROJECT_NAME}_default" \
  --env NT2W_DATABASE_URL \
  --volume "$root/backend/tests:/app/tests:ro" --workdir /app \
  nt2w-backend:local python -m tests.performance.load_measurement | tee "$report"
