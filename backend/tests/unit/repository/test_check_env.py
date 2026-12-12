"""`scripts/check-env.sh` (make up) warns about each name `.env` sets that is not a setting.

Nothing reads such a name, so a misspelt or lowercase setting would otherwise
be ignored without a word. `.env.example` is the list of settings; the tests of
`test_env_defaults.py` keep it complete. A warning does not stop the stack.
"""

import os
import re
import subprocess
from pathlib import Path

from tests.conftest import REPOSITORY

CHECK_ENV = REPOSITORY / "scripts" / "check-env.sh"
CREATE_ENV = REPOSITORY / "scripts" / "create-env.sh"


def check(env_file: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(CHECK_ENV)],
        capture_output=True,
        text=True,
        env={**os.environ, "NT2W_ENV_FILE": str(env_file)},
        check=False,
    )


def test_a_misspelt_and_a_lowercase_setting_are_named_and_the_stack_still_starts(
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "NT2W_LOG_LEVLE=DEBUG\n"
        "nt2w_session_lifetime_days=30\n"
        "NT2W_LOG_FORMAT=console\n"
        "# NT2W_NOT_A_SETTING=only a comment\n"
    )

    result = check(env_file)

    assert result.returncode == 0
    assert "NT2W_LOG_LEVLE" in result.stderr
    assert "spelling" in result.stderr
    assert "nt2w_session_lifetime_days" in result.stderr
    assert "use NT2W_SESSION_LIFETIME_DAYS" in result.stderr
    assert "NT2W_LOG_FORMAT" not in result.stderr
    assert "NT2W_NOT_A_SETTING" not in result.stderr
    assert len(result.stderr.splitlines()) == 2
    # .env holds secrets: a warning names the setting, never its value.
    assert "DEBUG" not in result.stderr
    assert "30" not in result.stderr


def test_a_misspelling_in_any_form_docker_compose_reads_is_named(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "export NT2W_LOG_LEVLE=DEBUG\n"
        "NT2W_SESION_LIFETIME_DAYS = 30\n"
        "NT2W_SYNC_MAX_DAY: 10\n"
        "NT2W_LOG-FORMAT=console\n"
        "export NT2W_LOG_FORMAT=console\n"
        "NT2W_SCHEDULER_TICK_SECONDS = 30\n"
    )

    result = check(env_file)

    reported = re.findall(r"sets (\S+),", result.stderr)
    assert sorted(reported) == sorted(
        ["NT2W_LOG_LEVLE", "NT2W_SESION_LIFETIME_DAYS", "NT2W_SYNC_MAX_DAY", "NT2W_LOG-FORMAT"]
    )


def test_no_warning_for_any_setting_env_example_lists_or_a_compose_variable(tmp_path: Path) -> None:
    listed = re.findall(
        r"^(?:# )?([A-Z][A-Z0-9_]*)=", (REPOSITORY / ".env.example").read_text(), re.M
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "".join(f"{name}=x\n" for name in listed) + "COMPOSE_PROJECT_NAME=nt2w-elsewhere\n"
    )

    result = check(env_file)

    assert len(listed) > 50, "the pattern no longer finds the settings of .env.example"
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_the_env_make_install_writes_passes(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    subprocess.run(
        [str(CREATE_ENV)],
        capture_output=True,
        env={**os.environ, "NT2W_ENV_FILE": str(env_file)},
        check=True,
    )

    result = check(env_file)

    assert (result.returncode, result.stderr) == (0, "")


def test_without_an_env_it_says_nothing(tmp_path: Path) -> None:
    """Docker Compose then stops with its own message: run make install."""
    result = check(tmp_path / ".env")

    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
