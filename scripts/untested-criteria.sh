#!/bin/sh
# List the acceptance criteria (AC-NN) in the specification that no test names.
#
# Tests name the criterion they prove (.claude/rules/tests.md). This is a
# report, not a gate: most criteria belong to milestones not yet built.

set -eu
cd "$(git rev-parse --show-toplevel)"

criteria=$(grep -oE '^\| AC-[0-9]+ \|' NT2W_Production_Spec_v0.5.md | grep -oE 'AC-[0-9]+')
named=$(git grep -hoE 'AC-[0-9]+' -- 'backend/tests' 'frontend/src/**/*.test.ts' 'frontend/src/**/*.test.tsx' 'frontend/e2e' 'scripts/stack-test.sh' 2>/dev/null | sort -u || true)

untested=0
for criterion in $criteria; do
  if ! printf '%s\n' "$named" | grep -qx "$criterion"; then
    echo "$criterion"
    untested=$((untested + 1))
  fi
done
echo "$untested of $(printf '%s\n' "$criteria" | wc -l | tr -d ' ') acceptance criteria have no test naming them." >&2
