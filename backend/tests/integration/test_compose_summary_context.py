"""The bundled Ollama's settings: the worker's context (ADR-0006), and no prompt cache (WI-024).

Without the first, Ollama on a CPU gives 4096 tokens and cuts a longer prompt
without an error. Without the second, copies of past prompts filled the
container's memory until the model's runner was killed. Docker Compose
resolves the file as it would when the stack starts; a value in the
environment wins over `.env.example`, as it would over `.env`.
"""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]


def resolved_services(environment: dict[str, str]) -> dict[str, Any]:
    resolved = subprocess.run(
        [
            "docker",
            "compose",
            "--file",
            str(ROOT / "compose.yaml"),
            "--env-file",
            str(ROOT / ".env.example"),
            "--profile",
            "ollama",
            "config",
            "--format",
            "json",
        ],
        env={**os.environ, **environment},
        capture_output=True,
        text=True,
        check=True,
    )
    services: dict[str, Any] = json.loads(resolved.stdout)["services"]
    return services


def test_ollama_serves_the_context_the_worker_sizes_its_prompts_for() -> None:
    services = resolved_services({"N2WATCH_SUMMARY_CONTEXT_TOKENS": "16384"})

    assert services["worker"]["environment"]["N2WATCH_SUMMARY_CONTEXT_TOKENS"] == "16384"
    assert services["ollama"]["environment"]["OLLAMA_CONTEXT_LENGTH"] == "16384"


def test_ollama_keeps_no_prompt_cache_that_would_outgrow_its_memory_limit() -> None:
    services = resolved_services({})

    assert services["ollama"]["environment"]["LLAMA_ARG_CACHE_RAM"] == "0"
