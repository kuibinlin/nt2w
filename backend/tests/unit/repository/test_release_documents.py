"""WI-031: the release documents agree with the repository they describe.

C1: every `make` target, script and `NT2W_` setting the setup guide names
exists, so that an operator who follows it never meets a command or a setting
that is not there.

C2: `scripts/version-manifest.sh --check` regenerates the manifest from the
lockfiles, images, interpreters and model settings, and compares it with
`docs/release/version-manifest.md`. It needs only the repository's files.
"""

import os
import re
import subprocess
from pathlib import Path

from nt2w.core.settings import (
    DEFAULT_SUMMARY_MODEL,
    TESTED_ALIGNER_REVISION,
    TESTED_MODEL_REVISIONS,
)
from tests.conftest import REPOSITORY

SCRIPT = REPOSITORY / "scripts" / "version-manifest.sh"
SETUP_GUIDE = REPOSITORY / "docs" / "operations" / "setup.md"


def test_c1_every_make_target_the_setup_guide_names_exists() -> None:
    guide = SETUP_GUIDE.read_text()
    makefile = (REPOSITORY / "Makefile").read_text()
    targets = set(re.findall(r"^([a-z-]+):", makefile, flags=re.MULTILINE))

    named = set(re.findall(r"\bmake ([a-z-]+)", guide))

    assert named, "the guide names no make target: the pattern no longer matches it"
    assert sorted(named - targets) == []


# The guide's example of a compose file the operator writes; not in the repository.
OPERATORS_OWN_FILES = {"compose.disk.yaml"}


def test_c1_every_file_and_setting_the_setup_guide_names_exists() -> None:
    guide = SETUP_GUIDE.read_text()
    env_example = (REPOSITORY / ".env.example").read_text()
    settings = set(re.findall(r"^#? ?(NT2W_[A-Z0-9_]+)=", env_example, flags=re.MULTILINE))

    # A name ending in "_" is a family, such as NT2W_ALERT_*, not one setting.
    named_settings = set(re.findall(r"\b(NT2W_[A-Z0-9_]*[A-Z0-9])\b(?!_)", guide))
    named_files = set(re.findall(r"`((?:scripts|docs)/[\w./-]+|compose[\w.-]*\.yaml)`", guide))

    assert named_settings and named_files
    assert sorted(named_settings - settings) == []
    missing_files = named_files - OPERATORS_OWN_FILES
    assert sorted(name for name in missing_files if not (REPOSITORY / name).exists()) == []


def run_check(manifest: Path | None = None) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    if manifest is not None:
        environment["NT2W_VERSION_MANIFEST"] = str(manifest)
    return subprocess.run(
        [str(SCRIPT), "--check"], capture_output=True, text=True, env=environment, check=False
    )


def test_c2_the_committed_manifest_is_current() -> None:
    result = run_check()

    assert result.returncode == 0, result.stderr


def test_c2_a_stale_manifest_fails_the_check_and_says_how_to_fix_it(tmp_path: Path) -> None:
    stale = tmp_path / "version-manifest.md"
    current = (REPOSITORY / "docs" / "release" / "version-manifest.md").read_text()
    stale.write_text(current + "| a package since removed | 1.0.0 |\n")

    result = run_check(stale)

    assert result.returncode == 1
    assert "run make version-manifest" in result.stderr


def test_env_example_shows_the_model_defaults_the_code_holds() -> None:
    """ADR-0028: the version manifest and the notices read them from .env.example."""
    shown = set((REPOSITORY / ".env.example").read_text().splitlines())

    assert {
        f"# NT2W_TRANSCRIPTION_MODEL_REVISION={TESTED_MODEL_REVISIONS['Qwen/Qwen3-ASR-0.6B']}",
        f"# NT2W_TRANSCRIPTION_ALIGNER_REVISION={TESTED_ALIGNER_REVISION}",
        f"# NT2W_SUMMARY_MODEL={DEFAULT_SUMMARY_MODEL}",
    } <= shown
