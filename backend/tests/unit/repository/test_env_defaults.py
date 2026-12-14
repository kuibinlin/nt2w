"""Every setting has one default, wherever it is written, and `.env` holds only what differs.

A setting left out of `.env` keeps its default (docs/operations/setup.md,
section 3). That default is written in three places: the code that reads it
(the backend's settings, or `backup/backup.sh` for the backup service),
`compose.yaml` (`${NT2W_X:-default}`), and the setting's commented-out line in
`.env.example`, which is what an operator reads. These tests keep the three the
same, and check that every setting `.env.example` offers reaches a container,
so that setting it in `.env` changes something.

`scripts/create-env.sh` (make install) writes a `.env` with the secrets and
nothing else but the two settings plain HTTP on the local network needs, so
that a later release's better default reaches the installation.
"""

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

from nt2w.core.settings import JobSettings, Settings
from tests.conftest import REPOSITORY

ENV_EXAMPLE = REPOSITORY / ".env.example"
CREATE_ENV = REPOSITORY / "scripts" / "create-env.sh"
COMPOSE_FILES = sorted(REPOSITORY.glob("compose*.yaml"))
# The backup service is a shell script, so it holds its own defaults too.
BACKUP_SCRIPT = REPOSITORY / "backup" / "backup.sh"

# The secrets: required, so `.env.example` shows each set to a placeholder.
SECRETS = {"NT2W_POSTGRES_PASSWORD", "NT2W_REDIS_PASSWORD", "NT2W_NOTIFICATION_KEY"}

# Section 5 of `.env.example`: compose.yaml builds these for the containers itself.
COMPOSE_BUILDS_ITSELF = {"NT2W_DATABASE_URL", "NT2W_REDIS_URL", "NT2W_API_INTERNAL_URL"}

# ADR-0029: `make up` reads NT2W_LAN_ACCESS, not a container, and sets
# NT2W_LISTEN_ADDRESS from it for Compose, so `.env` never sets that one
# (scripts/listen-address.sh).
READ_BY_MAKE_UP = {"NT2W_LAN_ACCESS"}
SET_BY_MAKE_UP = {"NT2W_LISTEN_ADDRESS"}

# Settings whose commented-out line is an example, not a default: unset, they
# are off, or their default depends on the host.
EXAMPLE_ONLY = COMPOSE_BUILDS_ITSELF | {
    "NT2W_PUBLIC_URL",
    "NT2W_METRICS_TOKEN",
    "NT2W_DOWNLOAD_FOLDER",  # the system's temporary folder
    "NT2W_BACKUP_FOLDER",  # a Docker volume
}


def example_lines() -> list[tuple[str, str, bool]]:
    """Each setting line of `.env.example`: its name, its value and whether it is commented out."""
    pattern = re.compile(r"^(# )?(NT2W_[A-Z0-9_]+)=(.*)$")
    return [
        (found.group(2), found.group(3), found.group(1) is not None)
        for found in map(pattern.match, ENV_EXAMPLE.read_text().splitlines())
        if found
    ]


def example_defaults() -> dict[str, str]:
    return {
        name: value
        for name, value, commented in example_lines()
        if commented and name not in EXAMPLE_ONLY
    }


def compose_text() -> str:
    return "\n".join(path.read_text() for path in COMPOSE_FILES)


def test_only_the_secrets_are_set_in_env_example_and_every_setting_is_shown_once() -> None:
    lines = example_lines()
    names = [name for name, _, _ in lines]

    assert {name for name, _, commented in lines if not commented} == SECRETS
    assert sorted(name for name in set(names) if names.count(name) > 1) == []


def test_every_backend_setting_is_offered_by_env_example() -> None:
    offered = {name for name, _, _ in example_lines()}
    fields = {f"NT2W_{field.upper()}" for field in JobSettings.model_fields}

    assert sorted(fields - offered) == []


def test_compose_and_backup_script_defaults_are_the_ones_env_example_shows() -> None:
    shown = example_defaults()
    pattern = r"\$\{(NT2W_[A-Z0-9_]+):-([^}]*)\}"
    in_backup_script = re.findall(pattern, BACKUP_SCRIPT.read_text())
    in_compose = re.findall(pattern, compose_text()) + in_backup_script

    assert in_compose and in_backup_script, (
        "no ${NT2W_X:-default} found: the pattern no longer matches"
    )
    mismatched = [
        (name, default, shown.get(name))
        for name, default in in_compose
        if name not in EXAMPLE_ONLY | SET_BY_MAKE_UP and shown.get(name) != default
    ]
    assert mismatched == []


def field_of(name: str) -> str:
    """The settings field an environment variable sets: NT2W_LOG_LEVEL sets log_level."""
    return name.removeprefix("NT2W_").lower()


def test_backend_defaults_are_the_ones_env_example_shows(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [name for name in os.environ if name.startswith("NT2W_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("NT2W_DATABASE_URL", "postgresql+psycopg://nt2w:x@localhost:5432/nt2w")
    monkeypatch.setenv("NT2W_REDIS_URL", "redis://:x@localhost:6379/0")
    built_in = JobSettings().model_dump()

    # Read through the settings, so that "false", "65536" or a JSON list compare as values.
    shown = {
        name: value
        for name, value in example_defaults().items()
        if field_of(name) in JobSettings.model_fields
    }
    for name, value in shown.items():
        monkeypatch.setenv(name, value)
    as_shown = JobSettings().model_dump()

    assert shown, "no backend setting found in .env.example"
    assert [name for name in shown if as_shown[field_of(name)] != built_in[field_of(name)]] == []


def test_every_setting_env_example_offers_reaches_a_container() -> None:
    compose = compose_text()

    def reaches(name: str) -> bool:
        interpolated = f"${{{name}:" in compose or f"${{{name}}}" in compose
        passed_through = re.search(rf"^\s+{name}:\s*$", compose, flags=re.MULTILINE)
        return interpolated or passed_through is not None

    offered = {name for name, _, _ in example_lines()} - COMPOSE_BUILDS_ITSELF - READ_BY_MAKE_UP
    assert sorted(name for name in offered if not reaches(name)) == []


def create_env(env_file: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(CREATE_ENV)],
        capture_output=True,
        text=True,
        env={**os.environ, "NT2W_ENV_FILE": str(env_file)},
        check=True,
    )


def settings_in(env_file: Path) -> dict[str, str]:
    lines = env_file.read_text().splitlines()
    return dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))


def test_a_new_env_holds_the_secrets_and_the_settings_for_plain_http_on_the_network_only(
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"

    create_env(env_file)

    settings = settings_in(env_file)
    assert set(settings) == SECRETS | {"NT2W_SESSION_COOKIE_SECURE", "NT2W_LAN_ACCESS"}
    assert settings["NT2W_SESSION_COOKIE_SECURE"] == "false"
    # ADR-0029: a new install is reachable from the local network.
    assert settings["NT2W_LAN_ACCESS"] == "true"
    for name in ("NT2W_POSTGRES_PASSWORD", "NT2W_REDIS_PASSWORD"):
        assert re.fullmatch(r"[A-Za-z0-9]{32,}", settings[name]), name
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600


def test_each_new_env_has_secrets_of_its_own(tmp_path: Path) -> None:
    first, second = tmp_path / "first.env", tmp_path / "second.env"

    create_env(first)
    create_env(second)

    for name in SECRETS:
        assert settings_in(first)[name] != settings_in(second)[name], name


def test_the_new_notification_key_is_one_the_backend_accepts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    create_env(env_file)
    monkeypatch.setenv("NT2W_DATABASE_URL", "postgresql+psycopg://nt2w:x@localhost:5432/nt2w")
    monkeypatch.setenv("NT2W_NOTIFICATION_KEY", settings_in(env_file)["NT2W_NOTIFICATION_KEY"])

    assert Settings().notification_key is not None


def test_an_existing_env_is_kept_and_only_given_the_secrets_it_lacks(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    # Written before the Redis password and the notification key existed, without a final newline.
    env_file.write_text("NT2W_POSTGRES_PASSWORD=kept\nNT2W_LOG_LEVEL=DEBUG")

    create_env(env_file)

    settings = settings_in(env_file)
    assert settings["NT2W_POSTGRES_PASSWORD"] == "kept"
    assert settings["NT2W_LOG_LEVEL"] == "DEBUG"
    assert set(settings) == {"NT2W_POSTGRES_PASSWORD", "NT2W_LOG_LEVEL"} | SECRETS
