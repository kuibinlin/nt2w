#!/bin/sh
# Warns about each name .env sets that is not a setting (make up), such as a
# misspelt or lowercase one. Nothing reads such a name, so its line has no
# effect, and without this nobody would know.
#
# .env.example is the list of settings: tests/unit/repository/test_env_defaults.py keeps
# it complete against the backend's settings and compose.yaml. Docker Compose's
# own COMPOSE_* variables are allowed too. A warning, not a stop: the stack
# starts all the same.
set -eu
cd "$(dirname "$0")/.."

# Another .env only for the tests of this script.
env_file=${NT2W_ENV_FILE:-.env}

# Without one, Docker Compose stops with its own message: run make install.
[ -f "$env_file" ] || exit 0

# Each setting, as .env.example shows it: commented out, or a secret's placeholder.
settings=$(sed -n -E 's/^(# )?([A-Z][A-Z0-9_]*)=.*/\2/p' .env.example)

is_setting() {
  printf '%s\n' "$settings" | grep -qx "$1"
}

# The name each line sets, in every form Docker Compose reads: NAME=value, with
# a leading "export", with spaces around the "=", or NAME: value. A name may
# hold "-" or ".": Compose reads it, though no setting is called so.
set_names=$(sed -n -E 's/^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_.-]*)[[:space:]]*[=:].*/\2/p' "$env_file" | sort -u)

for name in $set_names; do
  case "$name" in
    COMPOSE_*) continue ;;
  esac
  is_setting "$name" && continue

  uppercase=$(printf '%s' "$name" | tr '[:lower:]' '[:upper:]')
  if is_setting "$uppercase"; then
    advice="use $uppercase: setting names are uppercase"
  else
    advice="check its spelling against .env.example"
  fi
  echo "Warning: $env_file sets $name, which is not a setting, so it has no effect; $advice." >&2
done
