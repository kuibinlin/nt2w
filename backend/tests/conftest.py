"""Fixtures shared by unit and integration tests."""

import io
import json
import logging
from collections.abc import Iterator
from typing import Any

import pytest
import structlog
from pydantic import SecretStr

from n2watch.core.logging import configure_logging
from n2watch.core.settings import Settings

# Port 1 on this machine has nothing listening: a connection is refused at once.
UNREACHABLE_DATABASE_URL = "postgresql+psycopg://n2watch@127.0.0.1:1/n2watch"


class CapturedLogs:
    """Log output written to memory, read back as parsed JSON lines."""

    def __init__(self) -> None:
        self.stream = io.StringIO()

    def text(self) -> str:
        return self.stream.getvalue()

    def lines(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.text().splitlines()]


@pytest.fixture
def captured_logs() -> Iterator[CapturedLogs]:
    """Configure logging as the API does, in JSON, into memory; restore it afterwards."""
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    access = logging.getLogger("uvicorn.access")
    saved_access_disabled = access.disabled
    logs = CapturedLogs()
    configure_logging(
        Settings(database_url=SecretStr(UNREACHABLE_DATABASE_URL), log_format="json"), logs.stream
    )
    yield logs
    structlog.reset_defaults()
    root.handlers, root.level = saved_handlers, saved_level
    access.disabled = saved_access_disabled
