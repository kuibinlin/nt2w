#!/bin/sh
# Generate the frontend's API types from the backend's OpenAPI schema (OD-27).
#
#   scripts/api-types.sh          write frontend/src/shared/api/schema.ts
#   scripts/api-types.sh --check  fail if the committed file is out of date
#
# The types are committed so that the frontend builds without the backend; the
# check in `make check` keeps them from drifting.

set -eu
cd "$(git rev-parse --show-toplevel)"

target=frontend/src/shared/api/schema.ts
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

(cd backend && uv run --locked --quiet python -m n2watch.openapi) > "$work/openapi.json"

node="pnpm"
if command -v fnm >/dev/null; then node="fnm exec --using=.node-version pnpm"; fi
(
  cd frontend
  $node exec openapi-typescript "$work/openapi.json" --output "$work/schema.ts" --silent
  $node exec prettier --log-level warn --stdin-filepath src/shared/api/schema.ts < "$work/schema.ts" > "$work/schema.formatted.ts"
)

if [ "${1:-}" = "--check" ]; then
  if ! cmp -s "$work/schema.formatted.ts" "$target"; then
    echo "$target is out of date with the API: run make api-types and commit it." >&2
    exit 1
  fi
  exit 0
fi
mv "$work/schema.formatted.ts" "$target"
echo "Wrote $target"
