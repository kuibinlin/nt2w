#!/bin/sh
# Browser tests and screenshots of the frontend (WI-004).
#
#   scripts/browser-test.sh               the browser tests in frontend/e2e/, axe included
#   scripts/browser-test.sh screenshots   screenshots into frontend/screenshots/
#
# Builds the frontend image from the working tree (the image the stack runs),
# starts it on a private Docker network, and runs Playwright from its official
# image there, with frontend/ mounted. No browser is installed on the host and
# no port is published, so a running stack is left alone. Needs `make install`
# first: Playwright's test runner comes from frontend/node_modules.

set -eu

# The same version as @playwright/test in frontend/package.json (spec §18.1);
# change both together.
playwright_image=mcr.microsoft.com/playwright:v1.65.2-noble@sha256:d25b33f3d4d72b7cdc149823ebe8ced8df5d9cd2ceb543cfc92e1bfac071d2e5

case "${1:-tests}" in
  tests) selection=--grep-invert=@screenshot ;;
  screenshots) selection=--grep=@screenshot ;;
  *) echo "usage: $0 [screenshots]" >&2 && exit 2 ;;
esac

frontend=$(cd "$(dirname "$0")/../frontend" && pwd)
run=n2watch-browser-test-$$
image=

clean_up() {
  docker rm --force "$run" >/dev/null 2>&1 || true
  docker network rm "$run" >/dev/null 2>&1 || true
  [ -z "$image" ] || docker image rm "$image" >/dev/null 2>&1 || true
}
trap clean_up EXIT

echo "Building the frontend image"
image=$(docker build --quiet "$frontend")
docker network create "$run" >/dev/null

# The pages in the shell make no API calls; the address only satisfies the
# start-up check.
docker run --detach --name "$run" --network "$run" --network-alias frontend \
  --env N2WATCH_API_INTERNAL_URL=http://api.invalid:8000 "$image" >/dev/null

echo "Waiting for the frontend to answer"
attempts=0
until docker exec "$run" node --eval \
  'fetch("http://127.0.0.1:3000/").then((r) => process.exit(r.ok ? 0 : 1), () => process.exit(1))'; do
  attempts=$((attempts + 1))
  if [ "$attempts" -ge 30 ]; then
    docker logs "$run" >&2
    echo "browser-test FAILED: the frontend did not answer" >&2
    exit 1
  fi
  sleep 1
done

docker run --rm --init --ipc=host --network "$run" \
  --user "$(id -u):$(id -g)" --env HOME=/tmp \
  --env N2WATCH_BROWSER_TEST_URL=http://frontend:3000 \
  --volume "$frontend:/frontend" --workdir /frontend \
  "$playwright_image" \
  node node_modules/@playwright/test/cli.js test "$selection"
