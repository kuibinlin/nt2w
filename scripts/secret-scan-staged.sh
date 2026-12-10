#!/bin/sh
# Scan the staged changes for secrets with gitleaks, from its pinned image.
# The pre-commit hook runs this (.pre-commit-config.yaml).
#
# gitleaks reads the staged changes through git inside its container, and it
# passes when git shows it nothing. On a Mac the container's view of the
# repository can lag behind for a moment after `git add` or a commit: it then
# sees an old or empty index, and a secret would pass unscanned. So the
# container first checks that it sees the commit and the index that this
# machine sees, and that git can read the staged changes. If not, the scan is
# tried again; if it never does, it fails rather than passes.
#
# The repository is mounted at its own path, so that a linked worktree's
# pointer to its git directory, and the index git names when it commits with
# `-a`, mean the same inside the container.

set -eu

IMAGE=ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f
SEES_ANOTHER_STATE=75 # the container's exit status when it does not see what this machine sees

root=$(git rev-parse --show-toplevel)
cd "$root"
git_directory=$(git rev-parse --path-format=absolute --git-common-dir)

# A staged scan compares the index with the commit: one hash stands for both.
# Before the first commit there is no commit, and the index stands alone.
staged_here=$({ git rev-parse --verify --quiet HEAD || true; git ls-files --stage -z; } | git hash-object --stdin)

# In single quotes: the container's shell reads these variables, not this one.
# git's complaints about a view that lags are left out: the retry deals with it.
scan='
  staged_in_container=$(
    { git rev-parse --verify --quiet HEAD || true; git ls-files --stage -z; } 2>/dev/null | git hash-object --stdin
  )
  [ "$staged_in_container" = "$STAGED_HERE" ] || exit "$SEES_ANOTHER_STATE"
  git diff --staged --no-ext-diff >/dev/null 2>&1 || exit "$SEES_ANOTHER_STATE"
  exec gitleaks git --pre-commit --staged --redact --no-banner
'

for attempt in 1 2 3 4 5; do
  [ "$attempt" -eq 1 ] || sleep 1
  status=0
  # safe.directory: the mount may have another owner inside the container, and
  # git refuses to read it otherwise. GIT_INDEX_FILE, without a value, is
  # passed on only when git set it for this commit.
  docker run --rm --user "$(id -u):$(id -g)" \
    --volume "$root:$root:ro" --volume "$git_directory:$git_directory:ro" --workdir "$root" \
    --env GIT_CONFIG_COUNT=1 --env GIT_CONFIG_KEY_0=safe.directory --env "GIT_CONFIG_VALUE_0=*" \
    --env GIT_INDEX_FILE --env "STAGED_HERE=$staged_here" --env "SEES_ANOTHER_STATE=$SEES_ANOTHER_STATE" \
    --entrypoint sh "$IMAGE" -c "$scan" || status=$?
  [ "$status" -eq "$SEES_ANOTHER_STATE" ] || exit "$status"
done

echo "The secret scan did not run: after $attempt tries its container still did not see the staged changes." >&2
echo "Commit again. If it keeps failing, check that Docker can read this folder." >&2
exit 1
