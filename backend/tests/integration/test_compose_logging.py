"""WI-026 C13: every service's log is rotated, so that no log grows without bound (spec §17.8).

Docker Compose resolves the files as it would when the stack starts, with
`.env.example`'s placeholder secrets and every other setting at its default, with every profile and with each
native compose file the operator may add (`COMPOSE_FILE` in `.env.example`).
"""

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]

FILE_COMBINATIONS = [
    ["compose.yaml"],
    ["compose.yaml", "compose.native-transcription.yaml"],
    ["compose.yaml", "compose.native-summary-model.yaml"],
    [
        "compose.yaml",
        "compose.native-transcription.yaml",
        "compose.native-summary-model.yaml",
    ],
]


def resolved_services(files: list[str]) -> dict[str, dict[str, object]]:
    file_arguments = [argument for name in files for argument in ("--file", str(ROOT / name))]
    resolved = subprocess.run(
        [
            "docker",
            "compose",
            *file_arguments,
            "--env-file",
            str(ROOT / ".env.example"),
            "--profile",
            "asr",
            "--profile",
            "ollama",
            "config",
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    services: dict[str, dict[str, object]] = json.loads(resolved.stdout)["services"]
    return services


@pytest.mark.parametrize("files", FILE_COMBINATIONS, ids=lambda files: "+".join(files))
def test_c13_every_service_logs_to_rotated_files_of_bounded_size(files: list[str]) -> None:
    services = resolved_services(files)

    unbounded = {
        name: service.get("logging")
        for name, service in services.items()
        if service.get("logging")
        != {"driver": "json-file", "options": {"max-size": "10m", "max-file": "5"}}
    }

    assert len(services) == 11  # every service of every profile, the backup service included
    assert unbounded == {}
