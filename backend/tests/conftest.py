"""Fixtures shared by unit and integration tests."""

import io
import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import structlog
from pydantic import SecretStr

from nt2w.core.logging import configure_logging
from nt2w.core.settings import Settings

# The repository's root, for tests that read its files: Compose, scripts, documents.
REPOSITORY = Path(__file__).resolve().parents[2]

# Port 1 on this machine has nothing listening: a connection is refused at once.
UNREACHABLE_DATABASE_URL = "postgresql+psycopg://nt2w@127.0.0.1:1/nt2w"


class CapturedLogs:
    """Log output written to memory, read back as parsed JSON lines."""

    def __init__(self) -> None:
        self.stream = io.StringIO()

    def text(self) -> str:
        return self.stream.getvalue()

    def lines(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.text().splitlines()]


# The loggers configure_logging changes, restored after each test.
_CONFIGURED_LOGGERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access", "httpx2", "httpcore2")


@pytest.fixture
def captured_logs() -> Iterator[CapturedLogs]:
    """Configure logging as the API does, in JSON, into memory; restore it afterwards."""
    saved = {
        name: (logger.handlers[:], logger.level, logger.propagate, logger.disabled)
        for name, logger in ((name, logging.getLogger(name)) for name in _CONFIGURED_LOGGERS)
    }
    logs = CapturedLogs()
    configure_logging(
        Settings(database_url=SecretStr(UNREACHABLE_DATABASE_URL), log_format="json"), logs.stream
    )
    yield logs
    structlog.reset_defaults()
    for name, (handlers, level, propagate, disabled) in saved.items():
        logger = logging.getLogger(name)
        logger.handlers, logger.level, logger.propagate, logger.disabled = (
            handlers,
            level,
            propagate,
            disabled,
        )
