"""ADR-0029: the switch `NT2W_LAN_ACCESS` decides where `make up` publishes the frontend.

`scripts/listen-address.sh` turns the switch into the host address that
`compose.yaml` reads as `NT2W_LISTEN_ADDRESS`: every interface when it is true,
this machine only otherwise. A value it does not know stops `make up`, rather
than leave NT2W open or closed against what was meant.
"""

import os
import subprocess
from pathlib import Path

import pytest

from tests.conftest import REPOSITORY

LISTEN_ADDRESS = REPOSITORY / "scripts" / "listen-address.sh"
EVERY_INTERFACE = "0.0.0.0"
THIS_MACHINE_ONLY = "127.0.0.1"


def listen_address(
    env_file: Path, environment: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    inherited = {name: value for name, value in os.environ.items() if not name.startswith("NT2W_")}
    return subprocess.run(
        [str(LISTEN_ADDRESS)],
        capture_output=True,
        text=True,
        env={**inherited, "NT2W_ENV_FILE": str(env_file), **(environment or {})},
        check=False,
    )


@pytest.mark.parametrize(
    ("line", "address"),
    [
        ("NT2W_LAN_ACCESS=true", EVERY_INTERFACE),
        ("NT2W_LAN_ACCESS=True", EVERY_INTERFACE),
        ('NT2W_LAN_ACCESS="true"  # quoted, with a comment', EVERY_INTERFACE),
        ("NT2W_LAN_ACCESS=false", THIS_MACHINE_ONLY),
        ("# NT2W_LAN_ACCESS=true", THIS_MACHINE_ONLY),
        ("NT2W_LOG_LEVEL=INFO", THIS_MACHINE_ONLY),
    ],
)
def test_the_switch_in_env_gives_the_address(tmp_path: Path, line: str, address: str) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(line + "\n")

    result = listen_address(env_file)

    assert result.returncode == 0, result.stderr
    assert result.stdout == address + "\n"
    # Opening it says so, and how far; closing it says nothing.
    assert ("plain HTTP" in result.stderr) == (address == EVERY_INTERFACE)


def test_without_an_env_file_it_is_this_machine_only(tmp_path: Path) -> None:
    result = listen_address(tmp_path / "missing.env")

    assert result.stdout == THIS_MACHINE_ONLY + "\n"


@pytest.mark.parametrize("value", ["false", ""])
def test_the_environment_wins_over_env_even_empty_as_with_docker_compose(
    tmp_path: Path, value: str
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("NT2W_LAN_ACCESS=true\n")

    result = listen_address(env_file, {"NT2W_LAN_ACCESS": value})

    assert result.stdout == THIS_MACHINE_ONLY + "\n"


@pytest.mark.parametrize("value", ["yes", "ture", "0.0.0.0"])
def test_a_value_it_does_not_know_stops_make_up_and_names_the_switch(
    tmp_path: Path, value: str
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"NT2W_LAN_ACCESS={value}\n")

    result = listen_address(env_file)

    assert result.returncode != 0
    assert result.stdout == ""
    assert f'NT2W_LAN_ACCESS is "{value}" in {env_file}' in result.stderr
    assert "true or false" in result.stderr


def test_a_wrong_value_in_the_environment_is_said_to_be_there(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("NT2W_LAN_ACCESS=true\n")

    result = listen_address(env_file, {"NT2W_LAN_ACCESS": "yes"})

    assert result.returncode != 0
    assert 'NT2W_LAN_ACCESS is "yes" in the environment' in result.stderr


def test_make_up_finds_the_address_before_starting_anything_and_gives_it_to_compose() -> None:
    planned = subprocess.run(
        ["make", "--dry-run", "up"], cwd=REPOSITORY, capture_output=True, text=True, check=True
    ).stdout
    one_line = " ".join(planned.replace("\\\n", " ").split())

    assert (
        "address=$(scripts/listen-address.sh) && scripts/summary-model-native.sh start && "
        "NT2W_LISTEN_ADDRESS=$address docker compose up" in one_line
    )


@pytest.mark.parametrize("hops_line", ["NT2W_TRUSTED_PROXY_HOPS=1", "NT2W_TRUSTED_PROXY_HOPS=2"])
def test_behind_a_reverse_proxy_the_switch_on_stops_make_up(tmp_path: Path, hops_line: str) -> None:
    # A device on the network could go around the proxy and choose its own
    # X-Forwarded-For, escaping the sign-in limits (ADR-0024).
    env_file = tmp_path / ".env"
    env_file.write_text(f"NT2W_LAN_ACCESS=true\n{hops_line}\n")

    result = listen_address(env_file)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "NT2W_TRUSTED_PROXY_HOPS" in result.stderr
    assert "set NT2W_LAN_ACCESS=false" in result.stderr


@pytest.mark.parametrize(
    ("lines", "address"),
    [
        ("NT2W_LAN_ACCESS=true\nNT2W_TRUSTED_PROXY_HOPS=0\n", EVERY_INTERFACE),
        ("NT2W_LAN_ACCESS=false\nNT2W_TRUSTED_PROXY_HOPS=1\n", THIS_MACHINE_ONLY),
    ],
)
def test_without_a_proxy_or_with_the_switch_off_make_up_goes_on(
    tmp_path: Path, lines: str, address: str
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(lines)

    result = listen_address(env_file)

    assert result.returncode == 0, result.stderr
    assert result.stdout == address + "\n"


def test_a_proxy_declared_in_the_environment_counts_too(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("NT2W_LAN_ACCESS=true\nNT2W_TRUSTED_PROXY_HOPS=0\n")

    result = listen_address(env_file, {"NT2W_TRUSTED_PROXY_HOPS": "1"})

    assert result.returncode != 0
