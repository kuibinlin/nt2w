"""WI-035 C3: `compose.nvidia.yaml` builds the CUDA image and gives the GPU to transcription and Ollama.

Docker Compose resolves the files as it would when the stack starts, with
`.env.example`'s placeholder secrets and every other setting at its default. Nothing is built or started.
"""

from pathlib import Path

from tests.conftest import REPOSITORY
from tests.integration.compose_support import EVERY_PROFILE, resolved_services

ALL_NVIDIA_GPUS = [{"capabilities": ["gpu"], "driver": "nvidia", "count": -1}]


def test_c3_the_transcription_worker_gets_the_cuda_build_and_the_gpu_and_keeps_its_limits() -> None:
    plain = resolved_services("compose.yaml", profiles=EVERY_PROFILE)["transcription-worker"]
    nvidia = resolved_services("compose.yaml", "compose.nvidia.yaml", profiles=EVERY_PROFILE)[
        "transcription-worker"
    ]

    assert "args" not in plain["build"]
    assert nvidia["build"]["args"] == {"TORCH_BUILD": "cuda"}
    assert nvidia["image"] != plain["image"]
    assert nvidia["deploy"]["resources"]["reservations"]["devices"] == ALL_NVIDIA_GPUS
    assert nvidia["deploy"]["resources"]["limits"] == plain["deploy"]["resources"]["limits"]
    assert nvidia["cap_drop"] == ["ALL"]
    assert nvidia["security_opt"] == ["no-new-privileges:true"]


def test_the_transcription_image_copies_its_environment_from_the_folder_compose_passes() -> None:
    """The Dockerfile reads `asr-env/` as a named build context; nothing in CI builds that image."""
    build = resolved_services("compose.yaml", profiles=EVERY_PROFILE)["transcription-worker"][
        "build"
    ]
    dockerfile = (REPOSITORY / "backend" / "Dockerfile").read_text()

    assert (Path(build["additional_contexts"]["asr-env"]) / "uv.lock").is_file()
    assert "COPY --from=asr-env pyproject.toml uv.lock" in dockerfile


def test_c3_ollama_gets_the_gpu_and_nothing_else_changes() -> None:
    plain = resolved_services("compose.yaml", profiles=EVERY_PROFILE)
    nvidia = resolved_services("compose.yaml", "compose.nvidia.yaml", profiles=EVERY_PROFILE)

    assert nvidia["ollama"]["deploy"]["resources"]["reservations"]["devices"] == ALL_NVIDIA_GPUS
    assert "reservations" not in plain["ollama"]["deploy"]["resources"]
    unchanged = set(plain) - {"transcription-worker", "ollama"}
    assert {name: nvidia[name] for name in unchanged} == {name: plain[name] for name in unchanged}
