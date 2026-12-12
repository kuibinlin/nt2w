"""WI-035 C1: the asr-env/ environment installs PyTorch's CPU build unless the CUDA build is named.

`asr-env/pyproject.toml` holds PyTorch in two groups that cannot be installed
together (ADR-0026). Every `uv sync` and `uv run` that names no group gets the
`cpu` one, and the version manifest lists that group's pin for both builds.
"""

import tomllib
from pathlib import Path
from typing import Any

ASR_PROJECT = Path(__file__).resolve().parents[4] / "asr-env" / "pyproject.toml"


def asr_project() -> dict[str, Any]:
    return tomllib.loads(ASR_PROJECT.read_text())


def test_c1_the_cpu_build_is_the_default_and_the_two_builds_cannot_be_combined() -> None:
    uv = asr_project()["tool"]["uv"]

    assert uv["default-groups"] == ["cpu"]
    assert uv["conflicts"] == [[{"group": "cpu"}, {"group": "cuda"}]]


def test_c1_both_builds_pin_the_same_pytorch_and_the_project_itself_none() -> None:
    project = asr_project()
    groups = project["dependency-groups"]

    assert groups["cpu"] == groups["cuda"]
    assert [pin.split("==")[0] for pin in groups["cpu"]] == ["torch"]
    assert not [pin for pin in project["project"]["dependencies"] if pin.startswith("torch")]


def test_c1_only_pytorch_comes_from_pytorchs_indexes_each_build_from_its_own() -> None:
    uv = asr_project()["tool"]["uv"]

    assert set(uv["sources"]) == {"torch", "nt2w"}
    assert {(source["group"], source["index"]) for source in uv["sources"]["torch"]} == {
        ("cpu", "pytorch-cpu"),
        ("cuda", "pytorch-cu132"),
    }
    assert all(index["explicit"] for index in uv["index"])
