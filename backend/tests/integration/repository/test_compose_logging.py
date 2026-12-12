"""WI-026 C13: every service's log is rotated, so that no log grows without bound (spec §17.8).

Docker Compose resolves the files as it would when the stack starts, with
`.env.example`'s placeholder secrets and every other setting at its default, with every profile and with each
native compose file the operator may add (`COMPOSE_FILE` in `.env.example`).
"""

import pytest

from tests.integration.compose_support import EVERY_PROFILE, resolved_services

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


@pytest.mark.parametrize("files", FILE_COMBINATIONS, ids=lambda files: "+".join(files))
def test_c13_every_service_logs_to_rotated_files_of_bounded_size(files: list[str]) -> None:
    services = resolved_services(*files, profiles=EVERY_PROFILE)

    unbounded = {
        name: service.get("logging")
        for name, service in services.items()
        if service.get("logging")
        != {"driver": "json-file", "options": {"max-size": "10m", "max-file": "5"}}
    }

    assert len(services) == 11  # every service of every profile, the backup service included
    assert unbounded == {}
