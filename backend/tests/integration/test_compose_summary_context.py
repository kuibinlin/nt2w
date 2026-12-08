"""The bundled Ollama gives each model the context the worker sizes its prompts for (ADR-0006).

Without it, Ollama on a CPU gives 4096 tokens and cuts a longer prompt without
an error. Docker Compose resolves the file as it would when the stack starts;
a value in the environment wins over `.env.example`, as it would over `.env`.
"""

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_ollama_serves_the_context_the_worker_sizes_its_prompts_for() -> None:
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
        env={**os.environ, "N2WATCH_SUMMARY_CONTEXT_TOKENS": "16384"},
        capture_output=True,
        text=True,
        check=True,
    )
    services = json.loads(resolved.stdout)["services"]

    assert services["worker"]["environment"]["N2WATCH_SUMMARY_CONTEXT_TOKENS"] == "16384"
    assert services["ollama"]["environment"]["OLLAMA_CONTEXT_LENGTH"] == "16384"
