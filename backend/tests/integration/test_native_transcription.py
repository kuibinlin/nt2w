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
import stat
import subprocess
import time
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


# The stand-in for uv records the environment it was given, then ends, or, for
# the background tests, runs like the worker until it is stopped.
UV_RECORDS_ITS_ENVIRONMENT = 'env > "$(dirname "$0")/../environment"\n'
UV_RUNS_UNTIL_STOPPED = (
    'trap \'echo stopped > "$(dirname "$0")/../stopped"; exit 0\' TERM\n'
    + UV_RECORDS_ITS_ENVIRONMENT
    + "while :; do sleep 1 & wait $!; done\n"
)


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


def run_script(tmp_path: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SCRIPT), *arguments],
        env={
            "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin",
            "HOME": str(tmp_path),
            "N2WATCH_ENV_FILE": str(tmp_path / "test.env"),
            "N2WATCH_NATIVE_STATE_DIR": str(tmp_path / "state"),
        },
        capture_output=True,
        text=True,
        check=False,
    )


def environment_seen(tmp_path: Path) -> dict[str, str]:
    """What the stand-in for uv was given; empty if it never ran."""
    recorded = tmp_path / "environment"
    if not recorded.exists():
        return {}
    return dict(line.partition("=")[::2] for line in recorded.read_text().splitlines())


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


def wait_until_exists(path: Path) -> None:
    deadline = time.monotonic() + 10
    while not path.exists():
        assert time.monotonic() < deadline, f"{path.name} never appeared"
        time.sleep(0.05)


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
        pid = int(pid_file.read_text())
        wait_until_exists(tmp_path / "environment")
        assert environment_seen(tmp_path)["N2WATCH_REDIS_URL"].endswith("@127.0.0.1:56379/0")
        assert "N2WATCH_NOTIFICATION_KEY" not in environment_seen(tmp_path)

        # One at a time: a second start leaves it be, and the terminal's is refused.
        again = run_script(tmp_path, "start")
        assert again.returncode == 0
        assert "already running" in again.stdout
        assert int(pid_file.read_text()) == pid
        in_terminal = run_script(tmp_path)
        assert in_terminal.returncode == 1
        assert "already running in the background" in in_terminal.stderr

        stopped = run_script(tmp_path, "stop")
    finally:
        if pid_file.exists():
            os.kill(int(pid_file.read_text()), 9)

    assert stopped.returncode == 0, stopped.stderr
    assert (tmp_path / "stopped").exists()  # stopped with SIGTERM: its job is given back
    assert not is_running(pid)
    assert not pid_file.exists()


def test_c5_make_up_leaves_the_worker_alone_unless_env_chooses_it(tmp_path: Path) -> None:
    prepare(tmp_path, ENV_FILE, uv=UV_RUNS_UNTIL_STOPPED)

    result = run_script(tmp_path, "start")
    run_script(tmp_path, "stop")  # should there be one, not to leave it running

    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "state").exists()
    assert environment_seen(tmp_path) == {}


def test_c5_make_down_with_no_worker_in_the_background_does_nothing(tmp_path: Path) -> None:
    prepare(tmp_path, ENV_FILE)

    result = run_script(tmp_path, "stop")

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
