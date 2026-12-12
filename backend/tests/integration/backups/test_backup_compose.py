"""WI-027 C7: the backup service runs the database's own image, without the notification key.

pg_dump must be of the server's version, so `backup/Dockerfile` starts from
exactly the image and digest of compose.yaml's postgres service. Docker Compose
resolves the file as it would when the stack starts, here with
`.env.example`'s placeholder secrets and every other setting at its default.

That image declares a VOLUME the backup service never uses;
`test_every_volume_the_backup_image_declares_has_a_mount_of_its_own` keeps
each new backup container from leaving an empty unnamed volume behind.
"""

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from tests.integration.conftest import compose_image

ROOT = Path(__file__).resolve().parents[4]


def resolved_backup_service(extra_environment: dict[str, str] | None = None) -> dict[str, Any]:
    resolved = subprocess.run(
        [
            "docker",
            "compose",
            "--file",
            str(ROOT / "compose.yaml"),
            "--env-file",
            str(ROOT / ".env.example"),
            "config",
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
        check=True,
        # Only what the test sets: the settings of whoever runs the tests must not count.
        env={
            **{
                name: value
                for name, value in os.environ.items()
                if not name.startswith(("NT2W_", "COMPOSE_"))
            },
            **(extra_environment or {}),
        },
    )
    service: dict[str, Any] = json.loads(resolved.stdout)["services"]["backup"]
    return service


def test_c7_the_backup_image_is_built_on_the_databases_image() -> None:
    dockerfile = (ROOT / "backup" / "Dockerfile").read_text()

    [base] = re.findall(r"^FROM\s+(\S+)\s*$", dockerfile, re.MULTILINE)

    assert base == compose_image("postgres")


def test_c7_the_backup_service_gets_the_database_password_and_not_the_notification_key() -> None:
    environment = resolved_backup_service()["environment"]

    assert environment["PGHOST"] == "postgres"
    assert environment["PGDATABASE"] == "nt2w"
    assert "PGPASSWORD" in environment
    assert not any("NOTIFICATION" in name for name in environment)


def test_c7_the_dumps_go_to_a_named_volume_unless_a_host_folder_is_set() -> None:
    [by_default] = resolved_backup_service()["volumes"]
    [host_folder] = resolved_backup_service({"NT2W_BACKUP_FOLDER": "/srv/nt2w-backups"})["volumes"]

    assert (by_default["type"], by_default["source"], by_default["target"]) == (
        "volume",
        "backups",
        "/backups",
    )
    assert (host_folder["type"], host_folder["source"], host_folder["target"]) == (
        "bind",
        "/srv/nt2w-backups",
        "/backups",
    )


def volumes_declared_by(image: str) -> set[str]:
    """The paths `image` declares as VOLUME, pulling it first if it is not here yet."""
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode != 0:
        subprocess.run(["docker", "pull", "--quiet", image], check=True)
    inspected = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{json .Config.Volumes}}", image],
        capture_output=True,
        text=True,
        check=True,
    )
    return set(json.loads(inspected.stdout) or {})


def test_every_volume_the_backup_image_declares_has_a_mount_of_its_own() -> None:
    # Docker gives an unmounted declared path a new unnamed volume with every
    # new container, and `docker compose down` leaves it behind. The backup
    # image declares what its base declares, and
    # test_c7_the_backup_image_is_built_on_the_databases_image keeps that base
    # the postgres image.
    service = resolved_backup_service()
    mounted = {mount["target"] for mount in service["volumes"]}
    mounted |= {entry.split(":")[0] for entry in service.get("tmpfs", [])}

    unmounted = volumes_declared_by(compose_image("postgres")) - mounted

    assert unmounted == set()
