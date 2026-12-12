"""Running `scripts/notification-key.sh` on a made-up `.env`, for the key backup tests (WI-027 C4, C6)."""

import os
import subprocess
from pathlib import Path

from tests.conftest import REPOSITORY

SCRIPT = REPOSITORY / "scripts" / "notification-key.sh"
PASSPHRASE = "a made-up passphrase for this test"
OTHER_LINES = "# Settings\nNT2W_POSTGRES_PASSWORD=placeholder\nNT2W_PORT=3000\n"


def key_script(
    action: str,
    key_backup: Path,
    env_file: Path,
    passphrase: str = PASSPHRASE,
    answer: str = "",
) -> subprocess.CompletedProcess[str]:
    """Run the script; `answer` is what is typed at its question, if it asks one."""
    return subprocess.run(
        [str(SCRIPT), action, str(key_backup)],
        input=answer,
        capture_output=True,
        text=True,
        env={
            "PATH": os.environ["PATH"],
            "ENV_FILE": str(env_file),
            "NT2W_KEY_BACKUP_PASSPHRASE": passphrase,
        },
    )


def env_file_with_key(folder: Path, key: str, name: str = ".env") -> Path:
    env_file = folder / name
    env_file.write_text(f"{OTHER_LINES}NT2W_NOTIFICATION_KEY={key}\nNT2W_LOG_LEVEL=INFO\n")
    return env_file
