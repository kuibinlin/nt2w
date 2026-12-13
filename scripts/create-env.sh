#!/bin/sh
# Writes .env for a new installation (make install): the secrets, made at
# random, and the two settings plain HTTP on the local network needs. Every other
# setting keeps its default, so that a later release's better default reaches
# the installation; .env.example lists them all.
#
# An existing .env is never overwritten. One written before a secret existed is
# given that secret. Not the database password: the database was created with
# the one it has.
set -eu
cd "$(dirname "$0")/.."

# Another file only for the tests of this script.
env_file=${NT2W_ENV_FILE:-.env}

# Letters and digits only: the passwords are placed inside the database and
# Redis addresses.
random_password() {
  openssl rand -hex 24
}

# 32 random bytes in URL-safe base64: a Fernet key.
random_notification_key() {
  openssl rand -base64 32 | tr '+/' '-_'
}

umask 077 # it holds secrets: readable by its owner only

if [ ! -f "$env_file" ]; then
  cat >"$env_file" <<EOF
# NT2W settings for this installation, written by make install. Never commit
# or share this file: it holds secrets.
#
# A setting not set here keeps its default. .env.example lists every setting,
# with its default and what it does: to change one, copy its line here, remove
# the "# " and change the value, then run make up again.

# Secrets: keep them as they are. Back up the notification key once, apart
# from the database backups: make backup-key KEY_BACKUP=<file>
NT2W_POSTGRES_PASSWORD=$(random_password)
NT2W_REDIS_PASSWORD=$(random_password)
NT2W_NOTIFICATION_KEY=$(random_notification_key)

# make up serves plain HTTP, so the session cookie must be allowed without
# HTTPS. Behind a reverse proxy with HTTPS, set it to true.
NT2W_SESSION_COOKIE_SECURE=false

# Reachable from other devices on this network, at http://<this machine's
# address>:3000, over plain HTTP: only on a network you trust. false keeps it
# on this machine; behind a reverse proxy with HTTPS, set it to false.
NT2W_LAN_ACCESS=true

# Where transcription and summaries run: copy the lines of ONE choice from
# section 2 of .env.example here. Until then, videos are found but wait to be
# transcribed.
EOF
  echo "Created $env_file with random database and Redis passwords and a notification key, for plain HTTP on the local network."
fi

# A setting added below would otherwise join the last line.
if [ -n "$(tail -c 1 "$env_file")" ]; then
  echo >>"$env_file"
fi
if ! grep -q '^NT2W_REDIS_PASSWORD=' "$env_file"; then
  echo "NT2W_REDIS_PASSWORD=$(random_password)" >>"$env_file"
  echo "Added a random Redis password to $env_file."
fi
if ! grep -q '^NT2W_NOTIFICATION_KEY=' "$env_file"; then
  echo "NT2W_NOTIFICATION_KEY=$(random_notification_key)" >>"$env_file"
  echo "Added a random notification key to $env_file."
fi
chmod 600 "$env_file"
