#!/bin/sh
# The summary model's server, Ollama, run natively on a Mac, outside Docker, so
# that it uses the Mac's GPU, which a container cannot reach.
# COMPOSE_FILE in .env names compose.native-summary-model.yaml, which points
# the worker at it (.env.example).
#
#   summary-model-native.sh start   in the background, when COMPOSE_FILE chooses
#                                   it (make up): starts the server, pulls
#                                   NT2W_SUMMARY_MODEL if this machine lacks
#                                   it, and loads it; the server's log is
#                                   .local/summary-model.log
#   summary-model-native.sh stop    the one running, and with it the model (make down)
#
# It is a server of its own, apart from the one the Ollama app runs on port
# 11434: it gives every model the context the worker sizes its prompts for
# (ADR-0006), keeps the model loaded until it stops, and make down stops only
# it. Both read the models in ~/.ollama. It needs Ollama on this machine.
set -eu
cd "$(dirname "$0")/.."

# The port compose.native-summary-model.yaml points the worker at; unusual on
# purpose, so that it does not clash with the Ollama app's server.
PORT=51434
# Long enough for the server to answer; pulling and loading the model come after.
START_WAIT_SECONDS=30
STOP_WAIT_SECONDS=30
# Another .env and another folder only for the tests of this script.
env_file=${NT2W_ENV_FILE:-.env}
state_dir=${NT2W_NATIVE_STATE_DIR:-.local}
pid_file=$state_dir/summary-model.pid
log_file=$state_dir/summary-model.log

fail() {
  echo "$1" >&2
  exit 1
}

. scripts/env-file.sh # env_value

# Whether this process is the server. A process ID is reused once its process
# has ended.
is_server() {
  ps -p "$1" -o command= 2>/dev/null | grep -q 'ollama serve'
}

# The process ID of the server started by this script, if it still runs.
running_server() {
  [ -f "$pid_file" ] || return 0
  pid=$(cat "$pid_file")
  if is_server "$pid"; then
    echo "$pid"
  fi
}

case "${1:-}" in
  start) ;;
  stop)
    pid=$(running_server)
    rm -f "$pid_file"
    [ -n "$pid" ] || exit 0
    echo "Stopping the summary model's server"
    kill -TERM "$pid" 2>/dev/null || exit 0 # it has just ended by itself
    waited=0
    while is_server "$pid"; do
      if [ "$waited" -ge "$STOP_WAIT_SECONDS" ]; then
        pkill -KILL -P "$pid" || true # the runner that holds the model
        kill -KILL "$pid" 2>/dev/null || true
        break
      fi
      sleep 1
      waited=$((waited + 1))
    done
    exit 0
    ;;
  *) fail "Usage: $0 start | stop" ;;
esac

[ -f "$env_file" ] || fail "No $env_file here: run make install first."
case "${COMPOSE_FILE:-$(env_value COMPOSE_FILE)}" in
  *compose.native-summary-model.yaml*) ;;
  *) exit 0 ;; # this installation runs the model's server in a container, or elsewhere
esac

# The model, read as the worker reads NT2W_SUMMARY_MODEL: unset, the setting's
# default (DEFAULT_SUMMARY_MODEL in backend/src/nt2w/core/settings.py); empty,
# summaries are switched off, and no server is needed.
if [ -n "${NT2W_SUMMARY_MODEL+set}" ]; then
  model=$NT2W_SUMMARY_MODEL
elif grep -q '^NT2W_SUMMARY_MODEL=' "$env_file"; then
  model=$(env_value NT2W_SUMMARY_MODEL)
else
  model=qwen3:4b-instruct
fi
if [ -z "$model" ]; then
  echo "Summaries are switched off (NT2W_SUMMARY_MODEL is empty), so the summary model's server is not started."
  exit 0
fi

command -v ollama >/dev/null || fail "Ollama is not installed on this machine: https://ollama.com/download"

export OLLAMA_HOST="127.0.0.1:$PORT" # for the server, and for the ollama commands below

# Whether a server answers on the port. Asked with curl: on a Mac the ollama
# command, finding no server, opens the Ollama app, whose window comes forward.
answers() {
  curl --silent --fail --output /dev/null --max-time 2 "http://$OLLAMA_HOST/api/version"
}
if [ -n "$(running_server)" ]; then
  # It keeps the settings it started with; the model is checked again below.
  echo "The summary model's server is already running; to change its context length: make down, then make up."
else
  if answers; then
    fail "Something else already answers on $OLLAMA_HOST; stop it first."
  fi
  # Of .env, only the context length reaches the server. Unset, the default of
  # NT2W_SUMMARY_CONTEXT_TOKENS in backend/src/nt2w/core/settings.py (a test
  # keeps the two the same).
  context_tokens=${NT2W_SUMMARY_CONTEXT_TOKENS:-$(env_value NT2W_SUMMARY_CONTEXT_TOKENS)}
  mkdir -p "$state_dir"
  # No prompt cache, as in compose.yaml: it would only hold memory.
  OLLAMA_CONTEXT_LENGTH=${context_tokens:-8192} OLLAMA_KEEP_ALIVE=-1 LLAMA_ARG_CACHE_RAM=0 \
    nohup ollama serve >"$log_file" 2>&1 &
  pid=$!
  echo "$pid" >"$pid_file"
  # Wait until it answers, so that a failure to start is seen here, not later.
  waited=0
  until answers; do
    if ! kill -0 "$pid" 2>/dev/null || [ "$waited" -ge "$START_WAIT_SECONDS" ]; then
      kill -TERM "$pid" 2>/dev/null || true
      rm -f "$pid_file"
      tail -n 20 "$log_file" >&2
      fail "The summary model's server did not start (above, the end of $log_file)."
    fi
    sleep 1
    waited=$((waited + 1))
  done
fi

# From here on a problem is only the model's: the stack starts all the same,
# summaries wait for the model (ADR-0013), and the next make up tries again.
warn() {
  echo "$1 Summaries wait until it is fixed and make up is run again." >&2
  exit 0
}
# The name goes into JSON below: an Ollama name never needs quoting.
case "$model" in
  *[!A-Za-z0-9._:/-]*) warn "NT2W_SUMMARY_MODEL in $env_file is not an Ollama model name." ;;
esac
if ! ollama show "$model" >/dev/null 2>&1; then
  echo "Pulling $model, once"
  ollama pull "$model" || warn "Could not pull $model."
fi
# A request with no prompt loads the model and answers at once.
curl --silent --show-error --fail --output /dev/null \
  --data "{\"model\": \"$model\"}" "http://$OLLAMA_HOST/api/generate" ||
  warn "Could not load $model (the end of $log_file says why)."
echo "The summary model ($model) runs on this machine's GPU; its server's log is $log_file."
