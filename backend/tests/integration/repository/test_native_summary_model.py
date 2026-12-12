"""WI-024: the summary model's server run natively on a Mac, outside Docker.

C1: `compose.native-summary-model.yaml` points the worker at that server
through host.docker.internal and publishes no port. Docker Compose resolves the
files as it would when the stack starts, with `.env.example`'s placeholder secrets and every other setting at its default.

C2: `scripts/summary-model-native.sh start` (make up), when `.env` chooses it,
starts the server with the context the worker sizes its prompts for, pulls the
model if this machine lacks it and loads it; `stop` (make down) stops it.

The script's `ollama` and `curl` are stand-ins here, so nothing is downloaded
or loaded.
"""

import json
import os
import signal
import stat
import subprocess
from pathlib import Path

from nt2w.core.settings import DEFAULT_SUMMARY_MODEL, JobSettings
from tests.conftest import REPOSITORY

SCRIPT = REPOSITORY / "scripts" / "summary-model-native.sh"


def resolved_services(*compose_files: str) -> dict[str, dict[str, object]]:
    files = [argument for name in compose_files for argument in ("--file", str(REPOSITORY / name))]
    resolved = subprocess.run(
        ["docker", "compose", *files, "--env-file", str(REPOSITORY / ".env.example"), "config"]
        + ["--format", "json"],
        capture_output=True,
        text=True,
        check=True,
    )
    services: dict[str, dict[str, object]] = json.loads(resolved.stdout)["services"]
    return services


def test_c1_the_override_points_the_worker_at_this_machine_and_publishes_nothing() -> None:
    plain = resolved_services("compose.yaml")
    native = resolved_services("compose.yaml", "compose.native-summary-model.yaml")

    assert native["worker"]["environment"]["NT2W_SUMMARY_BASE_URL"] == (  # type: ignore[index]  # each service is untyped JSON
        "http://host.docker.internal:51434/v1"
    )
    assert plain["worker"]["environment"]["NT2W_SUMMARY_BASE_URL"] == (  # type: ignore[index]  # each service is untyped JSON
        "http://ollama:11434/v1"
    )
    assert [name for name, service in native.items() if service.get("ports")] == ["frontend"]


CHOSEN = "COMPOSE_FILE=compose.yaml:compose.native-summary-model.yaml\n"
ENV_FILE = """\
NT2W_NOTIFICATION_KEY=notification-key-placeholder
NT2W_SUMMARY_MODEL=summary-model:placeholder
NT2W_SUMMARY_CONTEXT_TOKENS=16384
"""

# Shared by both stand-ins: a server answers on the port once ours has started,
# or, when the folder holds `other-server`, someone else's does.
ANSWERING = """\
here="$(dirname "$0")/.."
answering() { [ -f "$here/environment" ] || [ -f "$here/other-server" ]; }
"""
# The stand-in for ollama. `serve` records its environment, says so and runs
# until SIGTERM, noting that it was stopped that way (`wait` lets the trap run
# at once). Any other command finding no server notes that it opened the
# Ollama app, as the real one does on a Mac. `show` knows no model unless the
# folder holds `has-model`; `pull` notes the model, and fails when the folder
# holds `offline`.
OLLAMA = (
    ANSWERING
    + """\
case "$1" in
  serve)
    trap 'echo stopped > "$here/stopped"; exit 0' TERM
    env > "$here/environment"
    echo serving
    while :; do sleep 1 & wait $!; done
    ;;
esac
answering || { echo "$*" >> "$here/opened-the-app"; exit 1; }
case "$1" in
  show) [ -f "$here/has-model" ] ;;
  pull) [ ! -f "$here/offline" ] && echo "$2" > "$here/pulled" ;;
esac
"""
)
OLLAMA_SERVE_FAILS = """\
case "$1" in
  serve) echo 'Error: listen tcp 127.0.0.1:51434: bind: address already in use' >&2; exit 1 ;;
  *) exit 1 ;;
esac
"""
# The stand-in for curl: asking for the server's version succeeds when a server
# answers; any other request is the model's load, and is noted.
CURL = (
    ANSWERING
    + """\
case "$*" in
  */api/version*) answering ;;
  *) echo "$@" > "$here/loaded" ;;
esac
"""
)


def write_program(folder: Path, name: str, body: str) -> None:
    program = folder / name
    program.write_text("#!/bin/sh\n" + body)
    program.chmod(program.stat().st_mode | stat.S_IEXEC)


def prepare(tmp_path: Path, env_file: str, *, ollama: str = OLLAMA) -> None:
    stand_ins = tmp_path / "bin"
    stand_ins.mkdir()
    write_program(stand_ins, "ollama", ollama)
    write_program(stand_ins, "curl", CURL)
    (tmp_path / "test.env").write_text(env_file)


def run_script(tmp_path: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SCRIPT), *arguments],
        env={
            "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin",
            "HOME": str(tmp_path),
            "NT2W_ENV_FILE": str(tmp_path / "test.env"),
            "NT2W_NATIVE_STATE_DIR": str(tmp_path / "state"),
        },
        capture_output=True,
        text=True,
        check=False,
    )


def server_environment(tmp_path: Path) -> dict[str, str]:
    lines = (tmp_path / "environment").read_text().splitlines()
    return dict(line.partition("=")[::2] for line in lines)


def is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_c2_make_up_starts_the_server_pulls_and_loads_the_model_and_make_down_stops_it(
    tmp_path: Path,
) -> None:
    prepare(tmp_path, ENV_FILE + CHOSEN)
    pid_file = tmp_path / "state" / "summary-model.pid"

    started = run_script(tmp_path, "start")
    try:
        assert started.returncode == 0, started.stderr
        pid = int(pid_file.read_text())
        seen = server_environment(tmp_path)
        assert seen["OLLAMA_HOST"] == "127.0.0.1:51434"
        assert seen["OLLAMA_CONTEXT_LENGTH"] == "16384"
        assert seen["OLLAMA_KEEP_ALIVE"] == "-1"
        assert seen["LLAMA_ARG_CACHE_RAM"] == "0"
        assert not (tmp_path / "opened-the-app").exists()  # its window would come forward
        assert "NT2W_NOTIFICATION_KEY" not in seen  # nothing from .env but the numbers
        assert "NT2W_SUMMARY_MODEL" not in seen
        assert (tmp_path / "pulled").read_text() == "summary-model:placeholder\n"
        loaded = (tmp_path / "loaded").read_text()
        assert '{"model": "summary-model:placeholder"}' in loaded
        assert "http://127.0.0.1:51434/api/generate" in loaded

        again = run_script(tmp_path, "start")
        assert again.returncode == 0
        assert "already running" in again.stdout
        assert int(pid_file.read_text()) == pid

        stopped = run_script(tmp_path, "stop")
    finally:
        if pid_file.exists():
            os.kill(int(pid_file.read_text()), signal.SIGKILL)

    assert stopped.returncode == 0, stopped.stderr
    assert (tmp_path / "stopped").exists()
    assert not is_running(pid)
    assert not pid_file.exists()


def test_c2_a_model_already_on_this_machine_is_not_pulled_and_the_context_is_the_workers_default(
    tmp_path: Path,
) -> None:
    """With no context length set, the server gets the one the worker sizes its prompts for."""
    workers_default = JobSettings.model_fields["summary_context_tokens"].default
    prepare(tmp_path, "NT2W_SUMMARY_MODEL=summary-model:placeholder\n" + CHOSEN)
    (tmp_path / "has-model").touch()

    try:
        started = run_script(tmp_path, "start")
        assert started.returncode == 0, started.stderr
        assert server_environment(tmp_path)["OLLAMA_CONTEXT_LENGTH"] == str(workers_default)
        assert not (tmp_path / "pulled").exists()
        assert (tmp_path / "loaded").exists()
    finally:
        run_script(tmp_path, "stop")


def test_c2_with_no_model_set_the_default_is_pulled_and_loaded(tmp_path: Path) -> None:
    """ADR-0028: the same default as the worker's, so that both use one model."""
    prepare(tmp_path, CHOSEN)

    try:
        started = run_script(tmp_path, "start")
        assert started.returncode == 0, started.stderr
        assert (tmp_path / "pulled").read_text() == f"{DEFAULT_SUMMARY_MODEL}\n"
        assert (tmp_path / "loaded").exists()
    finally:
        run_script(tmp_path, "stop")


def test_c2_with_summaries_switched_off_no_server_is_started(tmp_path: Path) -> None:
    prepare(tmp_path, "NT2W_SUMMARY_MODEL=\n" + CHOSEN)

    started = run_script(tmp_path, "start")

    assert started.returncode == 0, started.stderr
    assert "Summaries are switched off" in started.stdout
    assert not (tmp_path / "state").exists()
    assert not (tmp_path / "environment").exists()  # the stand-in server never ran


def test_c2_a_quoted_model_name_is_read_as_docker_compose_reads_it(tmp_path: Path) -> None:
    prepare(tmp_path, 'NT2W_SUMMARY_MODEL="summary-model:placeholder"  # chosen\n' + CHOSEN)

    try:
        started = run_script(tmp_path, "start")
        assert started.returncode == 0, started.stderr
        assert (tmp_path / "pulled").read_text() == "summary-model:placeholder\n"
    finally:
        run_script(tmp_path, "stop")


def test_c2_a_failed_pull_leaves_the_stack_to_start_and_the_next_make_up_pulls_and_loads(
    tmp_path: Path,
) -> None:
    prepare(tmp_path, ENV_FILE + CHOSEN)
    (tmp_path / "offline").touch()

    try:
        offline = run_script(tmp_path, "start")
        assert offline.returncode == 0, offline.stderr  # make up goes on to start the stack
        assert "Could not pull summary-model:placeholder" in offline.stderr
        assert not (tmp_path / "loaded").exists()

        (tmp_path / "offline").unlink()
        again = run_script(tmp_path, "start")
        assert again.returncode == 0, again.stderr
        assert "already running" in again.stdout
        assert (tmp_path / "pulled").read_text() == "summary-model:placeholder\n"
        assert "summary-model:placeholder" in (tmp_path / "loaded").read_text()
    finally:
        run_script(tmp_path, "stop")


def test_c2_another_server_on_the_port_fails_make_up(tmp_path: Path) -> None:
    prepare(tmp_path, ENV_FILE + CHOSEN)
    (tmp_path / "other-server").touch()

    result = run_script(tmp_path, "start")

    assert result.returncode == 1
    assert "Something else already answers on 127.0.0.1:51434" in result.stderr
    assert not (tmp_path / "opened-the-app").exists()
    assert not (tmp_path / "environment").exists()  # no server of ours was started
    assert not (tmp_path / "loaded").exists()


def test_c2_a_server_that_cannot_start_fails_make_up_with_the_end_of_its_log(
    tmp_path: Path,
) -> None:
    prepare(tmp_path, ENV_FILE + CHOSEN, ollama=OLLAMA_SERVE_FAILS)

    result = run_script(tmp_path, "start")

    assert result.returncode == 1
    assert "did not start" in result.stderr
    assert "address already in use" in result.stderr
    assert not (tmp_path / "opened-the-app").exists()
    assert not (tmp_path / "state" / "summary-model.pid").exists()


def test_c2_make_up_leaves_it_alone_unless_env_chooses_it(tmp_path: Path) -> None:
    prepare(tmp_path, ENV_FILE)

    result = run_script(tmp_path, "start")

    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "state").exists()
    assert not (tmp_path / "environment").exists()


def test_c2_make_down_with_no_server_running_does_nothing(tmp_path: Path) -> None:
    prepare(tmp_path, ENV_FILE)

    result = run_script(tmp_path, "stop")

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
