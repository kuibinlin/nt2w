#!/bin/sh
# Prints the host address the frontend's port is published on (make up), from
# the switch NT2W_LAN_ACCESS: 0.0.0.0, every interface, when it is true;
# 127.0.0.1, this machine only, otherwise (ADR-0029). compose.yaml reads the
# address as NT2W_LISTEN_ADDRESS, and keeps 127.0.0.1 when nothing sets it.
#
# Stops make up, before anything starts, when the switch is neither true nor
# false, so that a misspelt switch does not leave NT2W open or closed against
# what was meant; and when it is true behind a reverse proxy
# (NT2W_TRUSTED_PROXY_HOPS above 0), where a device on the network could go
# around the proxy and choose its own X-Forwarded-For, escaping the sign-in
# limits (ADR-0024).
set -eu
cd "$(dirname "$0")/.."

# Another .env only for the tests of this script.
env_file=${NT2W_ENV_FILE:-.env}
. scripts/env-file.sh

# A value in .env; nothing without one. As with Docker Compose, a setting
# set in the environment, even empty, wins over it.
from_env_file() {
  if [ -f "$env_file" ]; then
    env_value "$1"
  fi
}

if [ -n "${NT2W_LAN_ACCESS+set}" ]; then
  switch=$NT2W_LAN_ACCESS
  switch_set_in="the environment"
else
  switch=$(from_env_file NT2W_LAN_ACCESS)
  switch_set_in=$env_file
fi
if [ -n "${NT2W_TRUSTED_PROXY_HOPS+set}" ]; then
  proxy_hops=$NT2W_TRUSTED_PROXY_HOPS
else
  proxy_hops=$(from_env_file NT2W_TRUSTED_PROXY_HOPS)
fi

case "$(printf '%s' "$switch" | tr '[:upper:]' '[:lower:]')" in
  true)
    if [ -n "$proxy_hops" ] && [ "$proxy_hops" != 0 ]; then
      echo "NT2W_LAN_ACCESS is true, but NT2W_TRUSTED_PROXY_HOPS is $proxy_hops: behind a reverse proxy, set NT2W_LAN_ACCESS=false, so that the proxy is the only way in." >&2
      exit 1
    fi
    echo "NT2W_LAN_ACCESS is true: NT2W answers on every address of this machine, over plain HTTP. Only on a network you trust (docs/operations/setup.md, section 6)." >&2
    echo 0.0.0.0
    ;;
  false | '') echo 127.0.0.1 ;;
  *)
    echo "NT2W_LAN_ACCESS is \"$switch\" in $switch_set_in: set it to true or false." >&2
    exit 1
    ;;
esac
