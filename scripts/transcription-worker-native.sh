#!/bin/sh
# The transcription worker run natively, outside Docker (spec §19.10).
# On a Mac it uses the GPU (mps, which NT2W_TRANSCRIPTION_DEVICE=auto takes
# there), which a container cannot reach. The rest of the stack runs in Docker,
# with PostgreSQL and Redis open to this machine only: COMPOSE_FILE in .env
# names compose.native-transcription.yaml (.env.example).
#
#   transcription-worker-native.sh         in this terminal; Ctrl+C stops it
#   transcription-worker-native.sh start   in the background, when COMPOSE_FILE
#                                          chooses it (make up); its log is
#                                          .local/transcription-worker.log
#   transcription-worker-native.sh stop    the one running, either way (make down)
#
# Only one runs at a time: each takes jobs and needs about 12 GB.
#
# It runs the same program as the container's worker, from the asr-env/
# environment, with the settings compose.yaml gives that worker, read from
# .env; it reaches PostgreSQL and Redis on 127.0.0.1 and logs for a terminal.
# It needs FFmpeg on this machine. The models are downloaded on the first job
# into Hugging Face's cache in the home folder (about 3.5 GB).
set -eu
cd "$(dirname "$0")/.."

# The ports compose.native-transcription.yaml publishes.
POSTGRES_PORT=55432
REDIS_PORT=56379
# Long enough for a job to be given back (a few seconds); its lease covers the rest.
STOP_WAIT_SECONDS=30
# Long enough to rebuild the asr-env/ environment's copy of the backend and load it.
START_WAIT_SECONDS=120
# Another .env and another folder only for the tests of this script.
env_file=${NT2W_ENV_FILE:-.env}
state_dir=${NT2W_NATIVE_STATE_DIR:-.local}
pid_file=$state_dir/transcription-worker.pid
log_file=$state_dir/transcription-worker.log

fail() {
  echo "$1" >&2
  exit 1
}

. scripts/env-file.sh # env_value

# Whether this process is the worker. A process ID is reused once its process
# has ended, and one that has ended but not been collected yet no longer shows
# its command.
is_worker() {
  ps -p "$1" -o command= 2>/dev/null | grep -q 'nt2w.worker_main transcription'
}

# The process ID of the worker started by this script, in the background or in
# a terminal, if it still runs.
running_worker() {
  [ -f "$pid_file" ] || return 0
  pid=$(cat "$pid_file")
  if is_worker "$pid"; then
    echo "$pid"
  fi
}

mode=${1:-foreground}
case "$mode" in
  foreground | start) ;;
  stop)
    pid=$(running_worker)
    rm -f "$pid_file"
    [ -n "$pid" ] || exit 0
    echo "Stopping the transcription worker"
    kill -TERM "$pid" 2>/dev/null || exit 0 # it has just ended by itself
    waited=0
    while is_worker "$pid"; do
      if [ "$waited" -ge "$STOP_WAIT_SECONDS" ]; then
        pkill -KILL -P "$pid" || true # uv's child, the worker itself
        kill -KILL "$pid" 2>/dev/null || true
        break
      fi
      sleep 1
      waited=$((waited + 1))
    done
    exit 0
    ;;
  *) fail "Usage: $0 [start | stop]" ;;
esac

[ -f "$env_file" ] || fail "No $env_file here: run make install first."

if [ "$mode" = start ]; then
  case "${COMPOSE_FILE:-$(env_value COMPOSE_FILE)}" in
    *compose.native-transcription.yaml*) ;;
    *)
      case ",${COMPOSE_PROFILES:-$(env_value COMPOSE_PROFILES)}," in
        *,asr,*) ;; # the worker runs in its container
        *) echo "No transcription worker runs on this machine, so videos wait to be transcribed: choose where it runs in $env_file (section 2 of .env.example)." ;;
      esac
      exit 0
      ;;
  esac
fi
if [ -n "$(running_worker)" ]; then
  [ "$mode" = start ] || fail "The transcription worker is already running: make down stops it."
  # It runs the code as it was when it started.
  echo "The transcription worker is already running; to run changed code: make down, then make up."
  exit 0
fi

if [ -n "$(docker compose --profile asr ps --status running --quiet transcription-worker 2>/dev/null)" ]; then
  fail "The container's transcription worker is running: stop it first (docker compose --profile asr stop transcription-worker)."
fi

# The two passwords become part of URLs: make install writes letters and digits.
for name in NT2W_POSTGRES_PASSWORD NT2W_REDIS_PASSWORD; do
  case "$(env_value "$name")" in
    '' | *[!A-Za-z0-9]*) fail "$name in $env_file must be letters and digits only (make install writes one)." ;;
  esac
done
export NT2W_DATABASE_URL="postgresql+psycopg://nt2w:$(env_value NT2W_POSTGRES_PASSWORD)@127.0.0.1:$POSTGRES_PORT/nt2w"
export NT2W_REDIS_URL="redis://:$(env_value NT2W_REDIS_PASSWORD)@127.0.0.1:$REDIS_PORT/0"
export NT2W_LOG_FORMAT="${NT2W_LOG_FORMAT:-console}"

# Only what compose.yaml gives the container's worker, so that this process,
# which handles downloaded media, never holds the notification key (ADR-0013).
# A value already set in the shell wins.
for name in $(grep -oE '^NT2W_(TRANSCRIPTION|DOWNLOAD|JOB)_[A-Z0-9_]+|^NT2W_LOG_LEVEL' "$env_file" | sort -u); do
  if [ -z "$(printenv "$name" || true)" ]; then
    export "$name=$(env_value "$name")"
  fi
done

# The worker. The asr-env/ environment installs its own copy of the backend;
# rebuilding it each time runs the code as it is now, not as at the last install.
set -- uv run --locked --project asr-env --reinstall-package nt2w \
  python -m nt2w.worker_main transcription

mkdir -p "$state_dir"
if [ "$mode" = foreground ]; then
  echo $$ >"$pid_file" # exec keeps the process ID
  exec "$@"
fi

nohup "$@" >"$log_file" 2>&1 &
pid=$!
echo "$pid" >"$pid_file"
# Wait until it is ready, so that a failure to start is seen here, not later.
waited=0
until grep -q 'worker started' "$log_file"; do
  if ! kill -0 "$pid" 2>/dev/null; then
    rm -f "$pid_file"
    tail -n 20 "$log_file" >&2
    fail "The transcription worker did not start (above, the end of $log_file)."
  fi
  if [ "$waited" -ge "$START_WAIT_SECONDS" ]; then
    echo "The transcription worker is still starting; make transcription-log follows its log."
    exit 0
  fi
  sleep 1
  waited=$((waited + 1))
done
echo "The transcription worker runs in the background; make transcription-log follows its log."
