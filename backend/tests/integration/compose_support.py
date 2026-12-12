"""The services as Docker Compose resolves them when the stack starts, for tests of the Compose files.

Every setting is at its default and the secrets are `.env.example`'s
placeholders, unless a test gives its own env file. Nothing is built or
started. The settings of whoever runs the tests do not count: their `NT2W_` and
`COMPOSE_` variables are left out, so that the same files give the same answer
on every machine.
"""

import json
import os
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from tests.conftest import REPOSITORY

# Every service, those behind a profile too.
EVERY_PROFILE = ("asr", "ollama")


def resolved_services(
    *compose_files: str,
    profiles: Sequence[str] = (),
    environment: dict[str, str] | None = None,
    env_file: Path = REPOSITORY / ".env.example",
) -> dict[str, Any]:
    """Each service by name, as untyped JSON. Without files, `compose.yaml` alone."""
    files = compose_files or ("compose.yaml",)
    resolved = subprocess.run(
        ["docker", "compose"]
        + [argument for name in files for argument in ("--file", str(REPOSITORY / name))]
        + ["--env-file", str(env_file)]
        + [argument for profile in profiles for argument in ("--profile", profile)]
        + ["config", "--format", "json"],
        capture_output=True,
        text=True,
        check=True,
        env={
            **{
                name: value
                for name, value in os.environ.items()
                if not name.startswith(("NT2W_", "COMPOSE_"))
            },
            **(environment or {}),
        },
    )
    services: dict[str, Any] = json.loads(resolved.stdout)["services"]
    return services
