#!/bin/sh
# Browser tests and screenshots of the pages.
#
#   scripts/browser-test.sh               the browser tests in frontend/e2e/, axe included
#   scripts/browser-test.sh screenshots   screenshots into frontend/screenshots/
#   scripts/browser-test.sh tests e2e/search.spec.ts
#                                         only the tests named; anything after the
#                                         first argument goes to Playwright
#
# Starts a stack of its own from the working tree (its own compose project,
# volumes and network, throwaway database and Redis passwords), makes a
# made-up administrator in it, and runs Playwright from its official image on
# the stack's network, with frontend/ mounted. No browser is installed on the
# host, and a running development stack is left alone. Needs `make install`
# first: Playwright's test runner comes from frontend/node_modules.

set -eu

# The same version as @playwright/test in frontend/package.json (spec §18.1);
# change both together.
playwright_image=mcr.microsoft.com/playwright:v1.65.2-noble@sha256:d25b33f3d4d72b7cdc149823ebe8ced8df5d9cd2ceb543cfc92e1bfac071d2e5

case "${1:-tests}" in
  tests) selection=--grep-invert=@screenshot ;;
  screenshots) selection=--grep=@screenshot ;;
  *) echo "usage: $0 [tests | screenshots] [Playwright arguments]" >&2 && exit 2 ;;
esac
[ $# -gt 0 ] && shift

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"

# Unique to this run, so that two runs (two worktrees, say) never share a stack.
export COMPOSE_PROJECT_NAME="nt2w-browser-test-$$"
# The default stack, whatever the operator's .env adds (no Ollama, no ports
# opened for the native transcription worker, which would clash with theirs).
export COMPOSE_FILE=compose.yaml COMPOSE_PROFILES=
# Playwright reaches the stack over its network; the host port is any free one.
export NT2W_PORT=0
export NT2W_POSTGRES_PASSWORD NT2W_REDIS_PASSWORD NT2W_NOTIFICATION_KEY
NT2W_POSTGRES_PASSWORD=$(openssl rand -hex 24)
NT2W_REDIS_PASSWORD=$(openssl rand -hex 24)
NT2W_NOTIFICATION_KEY=$(openssl rand -base64 32 | tr '+/' '-_')
# Playwright reaches the frontend over plain HTTP, at http://frontend:3000.
export NT2W_SESSION_COOKIE_SECURE=false
# A made-up account that exists only in this throwaway stack.
export NT2W_BROWSER_TEST_USERNAME=browser-test
export NT2W_BROWSER_TEST_PASSWORD=browser-test-password
# Open, so that the Request an account page can be tested.
export NT2W_SELF_REGISTRATION=true
# The tests search as the one browser-test account, far more often than a
# person would. Sign-in and registration are not counted per client here,
# since no proxy is trusted.
export NT2W_SEARCH_ACCOUNT_LIMIT=10000

clean_up() {
  docker compose down --volumes --remove-orphans >/dev/null 2>&1 || true
  # The session the tests shared; worthless once the stack is gone.
  rm -f "$root/frontend/e2e/.session.json"
}
trap clean_up EXIT

echo "Starting a stack of its own"
# Only the frontend and the API, with what they depend on. No worker, dispatcher
# or scheduler: following a channel queues its first sync, and a worker would
# then ask YouTube about made-up channels. Nothing here may reach YouTube.
if ! docker compose up --build --detach --wait frontend api >/dev/null 2>&1; then
  docker compose logs --tail 40 >&2
  echo "browser-test FAILED: the stack did not start" >&2
  exit 1
fi
printf '%s\n' "$NT2W_BROWSER_TEST_PASSWORD" | docker compose exec -T api \
  python -m nt2w.accounts.create_admin --username "$NT2W_BROWSER_TEST_USERNAME" \
  --email browser-test@example.org --password-stdin >/dev/null
# Made-up channels and videos for the library, Search and Admin tests: the
# stack cannot discover any, since it must not reach YouTube.
docker compose exec -T postgres psql --quiet --username nt2w --dbname nt2w \
  --set ON_ERROR_STOP=1 <frontend/e2e/library-seed.sql >/dev/null

docker run --rm --init --ipc=host --network "${COMPOSE_PROJECT_NAME}_default" \
  --user "$(id -u):$(id -g)" --env HOME=/tmp \
  --env NT2W_BROWSER_TEST_URL=http://frontend:3000 \
  --env NT2W_BROWSER_TEST_USERNAME --env NT2W_BROWSER_TEST_PASSWORD \
  --volume "$root/frontend:/frontend" --workdir /frontend \
  "$playwright_image" \
  node node_modules/@playwright/test/cli.js test "$selection" "$@"
