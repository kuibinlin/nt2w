#!/bin/sh
# The transcription worker run natively, outside Docker (WI-023, spec §19.10).
# On a Mac it uses the GPU (mps, which N2WATCH_TRANSCRIPTION_DEVICE=auto takes
# there), which a container cannot reach. The rest of the stack runs in Docker,
# with PostgreSQL and Redis open to this machine only: COMPOSE_FILE in .env
# names compose.native-transcription.yaml (.env.example).
#
#   transcription-worker-native.sh         in this terminal; Ctrl+C stops it
#   transcription-worker-native.sh start   in the background, when COMPOSE_FILE
#                                          chooses it (make up); its log is
#                                          .local/transcription-worker.log
#   transcription-worker-native.sh stop    the one started in the background (make down)
#
# It runs the same program as the container's worker, from the asr/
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
# Another .env and another folder only for the tests of this script.
env_file=${N2WATCH_ENV_FILE:-.env}
state_dir=${N2WATCH_NATIVE_STATE_DIR:-.local}
pid_file=$state_dir/transcription-worker.pid
log_file=$state_dir/transcription-worker.log

fail() {
  echo "$1" >&2
  exit 1
}

# One value from the env file, without printing it.
env_value() {
  sed -n "s/^$1=//p" "$env_file" | tail -n 1
}

# The process ID of the worker `start` left in the background, if it still runs.
background_worker() {
  [ -f "$pid_file" ] || return 0
  pid=$(cat "$pid_file")
  # A process ID is reused once its process has ended: it must still be this worker.
  if ps -p "$pid" -o command= 2>/dev/null | grep -q 'n2watch.worker_main transcription'; then
    echo "$pid"
  fi
}

mode=${1:-foreground}
case "$mode" in
  foreground | start) ;;
  stop)
    pid=$(background_worker)
    rm -f "$pid_file"
    [ -n "$pid" ] || exit 0
    echo "Stopping the transcription worker"
    kill -TERM "$pid"
    waited=0
    while kill -0 "$pid" 2>/dev/null; do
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
    *) exit 0 ;; # this installation keeps the worker in its container, or has none
  esac
fi
if [ -n "$(background_worker)" ]; then
  [ "$mode" = start ] || fail "The transcription worker is already running in the background: make down stops it."
  echo "The transcription worker is already running in the background."
  exit 0
fi

# Both would take jobs, and each needs about 12 GB.
if [ -n "$(docker compose --profile asr ps --status running --quiet transcription-worker 2>/dev/null)" ]; then
  fail "The container's transcription worker is running: stop it first (docker compose --profile asr stop transcription-worker)."
fi

# The two passwords become part of URLs: make install writes letters and digits.
for name in N2WATCH_POSTGRES_PASSWORD N2WATCH_REDIS_PASSWORD; do
  case "$(env_value "$name")" in
    '' | *[!A-Za-z0-9]*) fail "$name in $env_file must be letters and digits only (make install writes one)." ;;
  esac
done
export N2WATCH_DATABASE_URL="postgresql+psycopg://n2watch:$(env_value N2WATCH_POSTGRES_PASSWORD)@127.0.0.1:$POSTGRES_PORT/n2watch"
export N2WATCH_REDIS_URL="redis://:$(env_value N2WATCH_REDIS_PASSWORD)@127.0.0.1:$REDIS_PORT/0"
export N2WATCH_LOG_FORMAT="${N2WATCH_LOG_FORMAT:-console}"

# Only what compose.yaml gives the container's worker, so that this process,
# which handles downloaded media, never holds the notification key (ADR-0013).
# A value already set in the shell wins.
for name in $(grep -oE '^N2WATCH_(TRANSCRIPTION|DOWNLOAD|JOB)_[A-Z0-9_]+|^N2WATCH_LOG_LEVEL' "$env_file" | sort -u); do
  if [ -z "$(printenv "$name" || true)" ]; then
    export "$name=$(env_value "$name")"
  fi
done

# The worker. The asr/ environment installs its own copy of the backend;
# rebuilding it each time runs the code as it is now, not as at the last install.
set -- uv run --locked --project asr --reinstall-package n2watch \
  python -m n2watch.worker_main transcription

if [ "$mode" = start ]; then
  mkdir -p "$state_dir"
  nohup "$@" >"$log_file" 2>&1 &
  echo $! >"$pid_file"
  echo "The transcription worker runs in the background; make transcription-log follows its log."
  exit 0
fi
exec "$@"
