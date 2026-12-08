"""WI-023: the transcription worker run natively, outside Docker.

C2: the worker reaches PostgreSQL and Redis through ports that
`compose.native-transcription.yaml` publishes on this machine only; without
that file, only the frontend publishes a port (spec §17.1, the infra rule).
Docker Compose resolves the files as it would when the stack starts, here with
the placeholder values of `.env.example`.

C3: `scripts/transcription-worker-native.sh` gives the worker what the
container's worker gets, never the notification key (ADR-0013), and does not
start beside the container's worker. Its `uv` and `docker` are stand-ins here,
so nothing runs and no job is taken.
"""

import json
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


def write_program(folder: Path, name: str, body: str) -> None:
    program = folder / name
    program.write_text("#!/bin/sh\n" + body)
    program.chmod(program.stat().st_mode | stat.S_IEXEC)


def run_script(
    tmp_path: Path, env_file: str, *, container_worker_running: bool = False
) -> tuple[subprocess.CompletedProcess[str], dict[str, str]]:
    """Run the script with stand-ins for uv and docker; return its result and what `uv` was given."""
    stand_ins = tmp_path / "bin"
    stand_ins.mkdir()
    environment_seen = tmp_path / "environment"
    write_program(stand_ins, "uv", f'env > "{environment_seen}"\n')
    write_program(stand_ins, "docker", "echo abc123\n" if container_worker_running else "")
    (tmp_path / "test.env").write_text(env_file)

    result = subprocess.run(
        [str(SCRIPT)],
        env={
            "PATH": f"{stand_ins}:/usr/bin:/bin",
            "HOME": str(tmp_path),
            "N2WATCH_ENV_FILE": str(tmp_path / "test.env"),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    seen: dict[str, str] = {}
    if environment_seen.exists():
        for line in environment_seen.read_text().splitlines():
            name, _, value = line.partition("=")
            seen[name] = value
    return result, seen


def test_c3_the_worker_gets_its_settings_and_the_local_addresses_never_the_notification_key(
    tmp_path: Path,
) -> None:
    result, seen = run_script(tmp_path, ENV_FILE)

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
    result, seen = run_script(tmp_path, ENV_FILE, container_worker_running=True)

    assert result.returncode == 1
    assert "container's transcription worker is running" in result.stderr
    assert seen == {}


@pytest.mark.parametrize("password", ["", '"quoted"', "has space", "a@b"])
def test_c3_a_password_that_cannot_go_into_a_url_is_refused_with_its_name(
    tmp_path: Path, password: str
) -> None:
    env_file = ENV_FILE.replace("postgrespassword1", password)

    result, seen = run_script(tmp_path, env_file)

    assert result.returncode == 1
    assert "N2WATCH_POSTGRES_PASSWORD" in result.stderr
    assert password == "" or password not in result.stderr
    assert seen == {}
