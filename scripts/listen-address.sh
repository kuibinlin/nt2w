#!/bin/sh
# Prints the host address the frontend's port is published on (make up), from
# the switch NT2W_LAN_ACCESS: 0.0.0.0, every interface, when it is true;
# 127.0.0.1, this machine only, otherwise (ADR-0029). compose.yaml reads the
# address as NT2W_LISTEN_ADDRESS, and keeps 127.0.0.1 when nothing sets it.
#
# As with Docker Compose, a value in the environment wins over one in .env.
# A value other than true or false stops make up, so that a misspelt switch
# does not leave NT2W open or closed against what was meant.
set -eu
cd "$(dirname "$0")/.."

# Another .env only for the tests of this script.
env_file=${NT2W_ENV_FILE:-.env}
. scripts/env-file.sh

switch=${NT2W_LAN_ACCESS-}
if [ -z "$switch" ] && [ -f "$env_file" ]; then
  switch=$(env_value NT2W_LAN_ACCESS)
fi

case "$(printf '%s' "$switch" | tr '[:upper:]' '[:lower:]')" in
  true) echo 0.0.0.0 ;;
  false | '') echo 127.0.0.1 ;;
  *)
    echo "NT2W_LAN_ACCESS is \"$switch\": set it to true or false in $env_file." >&2
    exit 1
    ;;
esac
