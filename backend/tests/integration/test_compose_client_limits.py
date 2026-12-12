"""WI-029 C11: the API is given Redis and every limit WI-029 adds, as Compose resolves it.

Docker Compose resolves the file as it would when the stack starts, with
`.env.example` standing in for `.env`.
"""

import json
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]

LIMIT_SETTINGS = [
    "NT2W_CHANNELS_PER_USER",
    "NT2W_FOLLOWS_PER_HOUR",
    "NT2W_TRUSTED_PROXY_HOPS",
    "NT2W_SIGN_IN_CLIENT_LIMIT",
    "NT2W_SIGN_IN_CLIENT_WINDOW_MINUTES",
    "NT2W_REGISTRATION_CLIENT_LIMIT",
    "NT2W_REGISTRATION_CLIENT_WINDOW_MINUTES",
    "NT2W_SEARCH_ACCOUNT_LIMIT",
    "NT2W_SEARCH_ACCOUNT_WINDOW_MINUTES",
]


def resolved_api() -> dict[str, Any]:
    resolved = subprocess.run(
        [
            "docker",
            "compose",
            "--file",
            str(ROOT / "compose.yaml"),
            "--env-file",
            str(ROOT / ".env.example"),
            "config",
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    api: dict[str, Any] = json.loads(resolved.stdout)["services"]["api"]
    return api


def test_c11_every_limit_is_in_env_example_and_reaches_the_api() -> None:
    documented = (ROOT / ".env.example").read_text()
    api_environment = resolved_api()["environment"]

    for name in LIMIT_SETTINGS:
        assert f"\n# {name}=" in documented, name
        assert name in api_environment, name
    # The stack is published on 127.0.0.1 only: no reverse proxy to trust.
    assert api_environment["NT2W_TRUSTED_PROXY_HOPS"] == "0"


def test_c11_the_api_is_given_redis_and_waits_for_it() -> None:
    api = resolved_api()

    assert api["environment"]["NT2W_REDIS_URL"].startswith("redis://")
    assert api["depends_on"]["redis"]["condition"] == "service_healthy"
