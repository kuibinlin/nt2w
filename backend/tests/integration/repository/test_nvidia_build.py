"""WI-035 C3: `compose.nvidia.yaml` builds the CUDA image and gives the GPU to transcription and Ollama.

Docker Compose resolves the files as it would when the stack starts, with
`.env.example`'s placeholder secrets and every other setting at its default. Nothing is built or started.
"""

import json
import subprocess
from pathlib import Path
from typing import Any

from tests.conftest import REPOSITORY

ALL_NVIDIA_GPUS = [{"capabilities": ["gpu"], "driver": "nvidia", "count": -1}]


def resolved_services(*compose_files: str) -> dict[str, Any]:
    files = [argument for name in compose_files for argument in ("--file", str(REPOSITORY / name))]
    resolved = subprocess.run(
        ["docker", "compose", *files, "--env-file", str(REPOSITORY / ".env.example")]
        + ["--profile", "asr", "--profile", "ollama", "config", "--format", "json"],
        capture_output=True,
        text=True,
        check=True,
    )
    services: dict[str, Any] = json.loads(resolved.stdout)["services"]
    return services


def test_c3_the_transcription_worker_gets_the_cuda_build_and_the_gpu_and_keeps_its_limits() -> None:
    plain = resolved_services("compose.yaml")["transcription-worker"]
    nvidia = resolved_services("compose.yaml", "compose.nvidia.yaml")["transcription-worker"]

    assert "args" not in plain["build"]
    assert nvidia["build"]["args"] == {"TORCH_BUILD": "cuda"}
    assert nvidia["image"] != plain["image"]
    assert nvidia["deploy"]["resources"]["reservations"]["devices"] == ALL_NVIDIA_GPUS
    assert nvidia["deploy"]["resources"]["limits"] == plain["deploy"]["resources"]["limits"]
    assert nvidia["cap_drop"] == ["ALL"]
    assert nvidia["security_opt"] == ["no-new-privileges:true"]


def test_the_transcription_image_copies_its_environment_from_the_folder_compose_passes() -> None:
    """The Dockerfile reads `asr-env/` as a named build context; nothing in CI builds that image."""
    build = resolved_services("compose.yaml")["transcription-worker"]["build"]
    dockerfile = (REPOSITORY / "backend" / "Dockerfile").read_text()

    assert (Path(build["additional_contexts"]["asr-env"]) / "uv.lock").is_file()
    assert "COPY --from=asr-env pyproject.toml uv.lock" in dockerfile


def test_c3_ollama_gets_the_gpu_and_nothing_else_changes() -> None:
    plain = resolved_services("compose.yaml")
    nvidia = resolved_services("compose.yaml", "compose.nvidia.yaml")

    assert nvidia["ollama"]["deploy"]["resources"]["reservations"]["devices"] == ALL_NVIDIA_GPUS
    assert "reservations" not in plain["ollama"]["deploy"]["resources"]
    unchanged = set(plain) - {"transcription-worker", "ollama"}
    assert {name: nvidia[name] for name in unchanged} == {name: plain[name] for name in unchanged}
