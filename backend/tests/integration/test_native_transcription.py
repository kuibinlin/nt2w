"""WI-023: the transcription worker run natively, outside Docker.

C2: the worker reaches PostgreSQL and Redis through ports that
`compose.native-transcription.yaml` publishes on this machine only; without
that file, only the frontend publishes a port (spec §17.1, the infra rule).
Docker Compose resolves the files as it would when the stack starts, here with
the placeholder values of `.env.example`.

C3: `scripts/transcription-worker-native.sh` gives the worker what the
container's worker gets, never the notification key (ADR-0013), and does not
start beside the container's worker.

C5: `make up` starts it in the background when `.env` chooses it, one at a
time, and `make down` stops it.

The script's `uv` and `docker` are stand-ins here, so nothing runs and no job
is taken.
"""

import json
import os
import signal
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def published_ports(*compose_files: str) -> dict[str, list[tuple[str, str]]]:
    """Each service's published ports, as (host address, port), with these Compose files."""
    files = [argument for name in compose_files for argument in ("--file", str(ROOT / name))]
    resolved = subprocess.run(
        ["docker", "compose", *files, "--env-file", str(ROOT / ".env.example")]
        + ["--profile", "asr", "--profile", "ollama", "config", "--format", "json"],
        capture_output=True,
        text=True,
        check=True,
    )
    services = json.loads(resolved.stdout)["services"]
    return {
        name: [(port["host_ip"], port["published"]) for port in service["ports"]]
        for name, service in services.items()
        if service.get("ports")
    }


def test_c2_without_the_override_only_the_frontend_publishes_a_port() -> None:
    assert list(published_ports("compose.yaml")) == ["frontend"]


def test_c2_the_override_opens_postgres_and_redis_on_this_machine_only() -> None:
    ports = published_ports("compose.yaml", "compose.native-transcription.yaml")

    assert ports.keys() == {"frontend", "postgres", "redis"}
    assert ports["postgres"] == [("127.0.0.1", "55432")]
    assert ports["redis"] == [("127.0.0.1", "56379")]


SCRIPT = ROOT / "scripts" / "transcription-worker-native.sh"

ENV_FILE = """\
N2WATCH_POSTGRES_PASSWORD=postgrespassword1
N2WATCH_REDIS_PASSWORD=redispassword2
N2WATCH_NOTIFICATION_KEY=notification-key-placeholder
N2WATCH_SUMMARY_MODEL=summary-model-placeholder
N2WATCH_TRANSCRIPTION_MODEL_REVISION=0123456789abcdef0123456789abcdef01234567
N2WATCH_TRANSCRIPTION_DEVICE=mps
N2WATCH_JOB_MAX_ATTEMPTS=3
N2WATCH_LOG_LEVEL=DEBUG
"""


# The stand-ins for uv. The first records the environment it was given and
# ends. The second does that too, then behaves like the worker: it says it has
# started and runs until SIGTERM, noting that it was stopped that way. (`wait`
# lets the trap run at once; a plain `sleep 1` would hold it back until the
# second is up.) The third fails at once, as `uv run --locked` does when the
# lockfile is out of date.
UV_RECORDS_ITS_ENVIRONMENT = 'env > "$(dirname "$0")/../environment"\n'
UV_RUNS_UNTIL_STOPPED = (
    'trap \'echo stopped > "$(dirname "$0")/../stopped"; exit 0\' TERM\n'
    + UV_RECORDS_ITS_ENVIRONMENT
    + "echo worker started\n"
    + "while :; do sleep 1 & wait $!; done\n"
)
UV_FAILS = "echo 'error: the lockfile needs to be updated' >&2\nexit 2\n"


def write_program(folder: Path, name: str, body: str) -> None:
    program = folder / name
    program.write_text("#!/bin/sh\n" + body)
    program.chmod(program.stat().st_mode | stat.S_IEXEC)


def prepare(
    tmp_path: Path,
    env_file: str,
    *,
    uv: str = UV_RECORDS_ITS_ENVIRONMENT,
    container_worker_running: bool = False,
) -> None:
    """Write the stand-ins for uv and docker, and the env file the script reads."""
    stand_ins = tmp_path / "bin"
    stand_ins.mkdir()
    write_program(stand_ins, "uv", uv)
    write_program(stand_ins, "docker", "echo abc123\n" if container_worker_running else "")
    (tmp_path / "test.env").write_text(env_file)


def script_environment(tmp_path: Path) -> dict[str, str]:
    """The stand-ins first on the path, and this test's env file and state folder."""
    return {
        "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "N2WATCH_ENV_FILE": str(tmp_path / "test.env"),
        "N2WATCH_NATIVE_STATE_DIR": str(tmp_path / "state"),
    }


def run_script(tmp_path: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SCRIPT), *arguments],
        env=script_environment(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )


def environment_seen(tmp_path: Path) -> dict[str, str]:
    """What the stand-in for uv was given; empty if it never ran."""
    recorded = tmp_path / "environment"
    seen: dict[str, str] = {}
    if recorded.exists():
        for line in recorded.read_text().splitlines():
            name, _, value = line.partition("=")
            seen[name] = value
    return seen


def test_c3_the_worker_gets_its_settings_and_the_local_addresses_never_the_notification_key(
    tmp_path: Path,
) -> None:
    prepare(tmp_path, ENV_FILE)

    result = run_script(tmp_path)

    seen = environment_seen(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "N2WATCH_NOTIFICATION_KEY" not in seen
    assert "N2WATCH_SUMMARY_MODEL" not in seen
    assert seen["N2WATCH_DATABASE_URL"] == (
        "postgresql+psycopg://n2watch:postgrespassword1@127.0.0.1:55432/n2watch"
    )
    assert seen["N2WATCH_REDIS_URL"] == "redis://:redispassword2@127.0.0.1:56379/0"
    assert seen["N2WATCH_TRANSCRIPTION_DEVICE"] == "mps"
    assert seen["N2WATCH_JOB_MAX_ATTEMPTS"] == "3"
    assert seen["N2WATCH_LOG_LEVEL"] == "DEBUG"
    assert seen["N2WATCH_LOG_FORMAT"] == "console"


def test_c3_the_worker_does_not_start_beside_the_containers_worker(tmp_path: Path) -> None:
    prepare(tmp_path, ENV_FILE, container_worker_running=True)

    result = run_script(tmp_path)

    assert result.returncode == 1
    assert "container's transcription worker is running" in result.stderr
    assert environment_seen(tmp_path) == {}


@pytest.mark.parametrize("password", ["", '"quoted"', "has space", "a@b"])
def test_c3_a_password_that_cannot_go_into_a_url_is_refused_with_its_name(
    tmp_path: Path, password: str
) -> None:
    prepare(tmp_path, ENV_FILE.replace("postgrespassword1", password))

    result = run_script(tmp_path)

    assert result.returncode == 1
    assert "N2WATCH_POSTGRES_PASSWORD" in result.stderr
    assert password == "" or password not in result.stderr
    assert environment_seen(tmp_path) == {}


CHOSEN = "COMPOSE_FILE=compose.yaml:compose.native-transcription.yaml\n"


def is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_c5_make_up_starts_the_worker_in_the_background_and_make_down_stops_it(
    tmp_path: Path,
) -> None:
    prepare(tmp_path, ENV_FILE + CHOSEN, uv=UV_RUNS_UNTIL_STOPPED)
    pid_file = tmp_path / "state" / "transcription-worker.pid"

    started = run_script(tmp_path, "start")
    try:
        assert started.returncode == 0, started.stderr
        assert "runs in the background" in started.stdout  # it waited for "worker started"
        pid = int(pid_file.read_text())
        assert environment_seen(tmp_path)["N2WATCH_REDIS_URL"].endswith("@127.0.0.1:56379/0")
        assert "N2WATCH_NOTIFICATION_KEY" not in environment_seen(tmp_path)

        # One at a time: a second start leaves it be, and one in a terminal is refused.
        again = run_script(tmp_path, "start")
        assert again.returncode == 0
        assert "already running" in again.stdout
        assert int(pid_file.read_text()) == pid
        in_terminal = run_script(tmp_path)
        assert in_terminal.returncode == 1
        assert "already running" in in_terminal.stderr

        stopped = run_script(tmp_path, "stop")
    finally:
        if pid_file.exists():
            os.kill(int(pid_file.read_text()), signal.SIGKILL)

    assert stopped.returncode == 0, stopped.stderr
    assert (tmp_path / "stopped").exists()  # stopped with SIGTERM: its job is given back
    assert not is_running(pid)
    assert not pid_file.exists()


def test_c5_make_up_does_not_start_a_second_worker_beside_one_in_a_terminal(
    tmp_path: Path,
) -> None:
    prepare(tmp_path, ENV_FILE + CHOSEN, uv=UV_RUNS_UNTIL_STOPPED)
    in_terminal = subprocess.Popen(
        [str(SCRIPT)], env=script_environment(tmp_path), stdout=subprocess.PIPE, text=True
    )
    try:
        assert in_terminal.stdout is not None
        assert in_terminal.stdout.readline() == "worker started\n"

        started = run_script(tmp_path, "start")
        assert started.returncode == 0, started.stderr
        assert "already running" in started.stdout

        stopped = run_script(tmp_path, "stop")  # make down stops it too
        assert stopped.returncode == 0, stopped.stderr
        assert in_terminal.wait(timeout=10) == 0
    finally:
        in_terminal.kill()
        in_terminal.wait()

    assert (tmp_path / "stopped").exists()


def test_c5_a_worker_that_cannot_start_fails_make_up_with_the_end_of_its_log(
    tmp_path: Path,
) -> None:
    prepare(tmp_path, ENV_FILE + CHOSEN, uv=UV_FAILS)

    result = run_script(tmp_path, "start")

    assert result.returncode == 1
    assert "did not start" in result.stderr
    assert "the lockfile needs to be updated" in result.stderr
    assert not (tmp_path / "state" / "transcription-worker.pid").exists()


def test_c5_make_up_leaves_the_worker_alone_unless_env_chooses_it(tmp_path: Path) -> None:
    prepare(tmp_path, ENV_FILE, uv=UV_RUNS_UNTIL_STOPPED)

    result = run_script(tmp_path, "start")
    run_script(tmp_path, "stop")  # should there be one, not to leave it running

    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "state").exists()
    assert environment_seen(tmp_path) == {}


def test_c5_make_down_with_no_worker_running_does_nothing(tmp_path: Path) -> None:
    prepare(tmp_path, ENV_FILE)

    result = run_script(tmp_path, "stop")

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
