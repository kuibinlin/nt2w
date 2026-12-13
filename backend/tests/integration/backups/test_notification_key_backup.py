"""WI-027 C6: the notification key is backed up encrypted, apart from the dumps, and comes back whole.

`scripts/notification-key.sh` runs here on a made-up `.env` (ENV_FILE), with
the passphrase from NT2W_KEY_BACKUP_PASSPHRASE, as an unattended run would.
"""

import os
import re
import stat
import subprocess
from pathlib import Path

from cryptography.fernet import Fernet

from tests.integration.backups.support import (
    OTHER_LINES,
    PASSPHRASE,
    SCRIPT,
    env_file_with_key,
    key_script,
)

# A wrong passphrase, a decryption that yields no key and a file that is no key
# backup get one answer: about one wrong passphrase in 256 decrypts by chance.
NOT_OPENED = "could not be opened: a wrong passphrase, or not a key backup"


def test_c6_the_key_backup_holds_the_key_only_encrypted_and_only_for_its_owner(
    tmp_path: Path,
) -> None:
    key = Fernet.generate_key().decode()
    key_backup = tmp_path / "notification-key.enc"

    result = key_script("backup", key_backup, env_file_with_key(tmp_path, key))

    assert result.returncode == 0, result.stderr
    assert stat.S_IMODE(key_backup.stat().st_mode) == 0o600
    content = key_backup.read_text()
    assert key not in content
    assert key[:12] not in content
    assert "NT2W_NOTIFICATION_KEY" not in content
    assert key not in result.stdout + result.stderr
    assert PASSPHRASE not in result.stdout + result.stderr


def test_c6_restoring_the_key_backup_puts_the_same_key_into_another_env_file(
    tmp_path: Path,
) -> None:
    key = Fernet.generate_key().decode()
    key_backup = tmp_path / "notification-key.enc"
    assert key_script("backup", key_backup, env_file_with_key(tmp_path, key)).returncode == 0
    # A new machine: make install wrote a key of its own.
    new_machine = env_file_with_key(tmp_path, Fernet.generate_key().decode(), "new.env")

    result = key_script("restore", key_backup, new_machine, answer="replace\n")

    assert result.returncode == 0, result.stderr
    assert new_machine.read_text() == (
        f"{OTHER_LINES}NT2W_NOTIFICATION_KEY={key}\nNT2W_LOG_LEVEL=INFO\n"
    )
    assert stat.S_IMODE(new_machine.stat().st_mode) == 0o600
    assert not (tmp_path / "new.env.restoring").exists()
    assert key not in result.stdout + result.stderr


def test_c6_another_key_in_the_env_file_is_replaced_only_when_the_operator_says_so(
    tmp_path: Path,
) -> None:
    key_backup = tmp_path / "notification-key.enc"
    env_file = env_file_with_key(tmp_path, Fernet.generate_key().decode())
    assert key_script("backup", key_backup, env_file).returncode == 0
    # The machine's key is changed since: it may be the only one opening its destinations.
    in_use = env_file_with_key(tmp_path, Fernet.generate_key().decode(), "in-use.env")
    before = in_use.read_text()

    result = key_script("restore", key_backup, in_use, answer="yes\n")

    assert result.returncode == 1
    assert "holds another key" in result.stdout
    assert in_use.read_text() == before
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        ".env",
        "in-use.env",
        "notification-key.enc",
    ]


def test_c6_restoring_the_key_already_in_the_env_file_changes_nothing(tmp_path: Path) -> None:
    key_backup = tmp_path / "notification-key.enc"
    env_file = env_file_with_key(tmp_path, Fernet.generate_key().decode())
    assert key_script("backup", key_backup, env_file).returncode == 0
    before = env_file.read_text()

    result = key_script("restore", key_backup, env_file)

    assert result.returncode == 0, result.stderr
    assert "already holds the key" in result.stdout
    assert env_file.read_text() == before


def test_c6_a_wrong_passphrase_leaves_the_env_file_as_it_was(tmp_path: Path) -> None:
    key_backup = tmp_path / "notification-key.enc"
    assert (
        key_script(
            "backup", key_backup, env_file_with_key(tmp_path, Fernet.generate_key().decode())
        ).returncode
        == 0
    )
    new_machine = env_file_with_key(tmp_path, Fernet.generate_key().decode(), "new.env")
    before = new_machine.read_text()

    result = key_script("restore", key_backup, new_machine, passphrase="not the passphrase")

    assert result.returncode == 1
    assert NOT_OPENED in result.stderr
    assert new_machine.read_text() == before


def test_c6_a_backup_that_opens_but_holds_no_key_is_answered_as_a_wrong_passphrase(
    tmp_path: Path,
) -> None:
    """What the one wrong passphrase in 256 does: openssl decrypts it, to bytes that are no key."""
    opens_to_no_key = tmp_path / "notification-key.enc"
    subprocess.run(
        ["openssl", "enc", *_script_cipher_options(), "-salt", "-out", str(opens_to_no_key)]
        + ["-pass", "env:NT2W_KEY_BACKUP_PASSPHRASE"],
        input=b"\x8f\x02 bytes that are no key\n",
        check=True,
        env={"PATH": os.environ["PATH"], "NT2W_KEY_BACKUP_PASSPHRASE": PASSPHRASE},
    )
    env_file = env_file_with_key(tmp_path, Fernet.generate_key().decode())
    before = env_file.read_text()

    result = key_script("restore", opens_to_no_key, env_file)

    assert result.returncode == 1
    assert NOT_OPENED in result.stderr
    assert env_file.read_text() == before


def _script_cipher_options() -> list[str]:
    """The script's own openssl options, so that this file opens as its backups do."""
    found = re.search(r'^CIPHER_OPTIONS="([^"]+)"$', SCRIPT.read_text(), re.MULTILINE)
    assert found is not None
    return found.group(1).split()


def test_c6_a_file_that_is_not_a_key_backup_leaves_the_env_file_as_it_was(
    tmp_path: Path,
) -> None:
    not_a_key_backup = tmp_path / "nt2w-20261209T030000Z.dump"
    not_a_key_backup.write_bytes(b"PGDMP a database dump, not a key")
    env_file = env_file_with_key(tmp_path, Fernet.generate_key().decode())
    before = env_file.read_text()

    result = key_script("restore", not_a_key_backup, env_file)

    assert result.returncode == 1
    assert NOT_OPENED in result.stderr
    assert env_file.read_text() == before


def test_c6_an_existing_file_is_never_overwritten(tmp_path: Path) -> None:
    existing = tmp_path / "an-existing-file"
    existing.write_text("kept\n")

    result = key_script(
        "backup", existing, env_file_with_key(tmp_path, Fernet.generate_key().decode())
    )

    assert result.returncode == 1
    assert "already exists" in result.stderr
    assert existing.read_text() == "kept\n"


def test_c6_an_env_file_without_a_key_has_nothing_to_back_up(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(OTHER_LINES + "NT2W_NOTIFICATION_KEY=change-me\n")
    key_backup = tmp_path / "notification-key.enc"

    result = key_script("backup", key_backup, env_file)

    assert result.returncode == 1
    assert "is not one key" in result.stderr
    assert not key_backup.exists()
