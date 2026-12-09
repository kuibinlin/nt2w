"""WI-022 C9, WI-026 C15: only the services that need the notification key are given it (spec §17.7).

The API encrypts and tests destinations; the worker sends deliveries; the
scheduler sends alerts to administrators' destinations (ADR-0021, which is
why WI-026 added it to this list). The dispatcher, the transcription worker
and the migration job never read a credential, so a leak from one of them
must not reveal the key. Docker Compose resolves the
file's anchors and variables as it would when the stack starts, here from the
placeholder values in `.env.example`.
"""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_c9_only_the_api_the_worker_and_the_scheduler_get_the_notification_key() -> None:
    resolved = subprocess.run(
        [
            "docker",
            "compose",
            "--file",
            str(ROOT / "compose.yaml"),
            "--env-file",
            str(ROOT / ".env.example"),
            # Every service, those behind profiles too: the transcription
            # worker, which handles downloaded media, must never get the key.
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
    services = json.loads(resolved.stdout)["services"]

    holders = {
        name
        for name, service in services.items()
        if "NT2W_NOTIFICATION_KEY" in (service.get("environment") or {})
    }

    assert holders == {"api", "worker", "scheduler"}
