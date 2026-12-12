"""`docs/traceability.md` names the tests that prove each criterion and gate check; each one is there.

A test renamed or moved would otherwise leave its criterion pointing at
nothing, and nobody would notice until someone looked for the proof.

The register cites a file by its path from the repository's root, or by its
name alone when it is in the same folder as the file cited before it in that
row. A test name belongs to the file cited before it, or is written after
its file's path, as `path::name`.
"""

import re
from pathlib import Path

from tests.conftest import REPOSITORY

REGISTER = REPOSITORY / "docs" / "traceability.md"
CITED_FILE = re.compile(r"[\w./-]+\.(?:py|ts|tsx|sh|md)")
TEST_NAME = re.compile(r"test_\w+")


def citations() -> list[tuple[str, Path, str | None]]:
    """Each file the register cites, and each test name with the file it is cited from.

    Every row of its tables counts, the acceptance criteria and the gate checks,
    each labelled by its first cell.
    """
    found: list[tuple[str, Path, str | None]] = []
    for row in REGISTER.read_text().splitlines():
        if not row.startswith("| ") or row.startswith("|---"):
            continue
        criterion = row.split("|")[1].strip()
        current: Path | None = None
        for quoted in re.findall(r"`([^`]+)`", row):
            quoted, _, name = quoted.partition("::")
            if CITED_FILE.fullmatch(quoted):
                current = REPOSITORY / quoted if "/" in quoted else _beside(current, quoted)
                found.append((criterion, current, name or None))
            elif TEST_NAME.fullmatch(quoted):
                assert current is not None, f"{criterion}: {quoted} is cited before any file"
                found.append((criterion, current, quoted))
    return found


def _beside(previous: Path | None, name: str) -> Path:
    assert previous is not None, f"{name} is cited by name alone, before any path"
    return previous.parent / name


def test_the_register_cites_files_and_tests() -> None:
    cited = citations()

    assert len({path for _, path, _ in cited}) > 70, "the pattern no longer matches the register"
    assert len([name for _, _, name in cited if name]) > 150


def test_every_file_the_register_cites_exists() -> None:
    missing = sorted(
        {
            f"{criterion}: {path.relative_to(REPOSITORY)}"
            for criterion, path, _ in citations()
            if not path.is_file()
        }
    )

    assert missing == []


def test_every_test_the_register_names_is_defined_in_the_file_it_cites() -> None:
    missing = sorted(
        f"{criterion}: {path.relative_to(REPOSITORY)}::{name}"
        for criterion, path, name in citations()
        if name and path.is_file() and not re.search(rf"def {name}\b", path.read_text())
    )

    assert missing == []
