"""Structured logs: one JSON object per line, with secrets removed (spec section 17.8).

Our own code logs through structlog (`structlog.stdlib.get_logger(__name__)`);
uvicorn and SQLAlchemy log through the standard library. Both go through the
same processors, so every line has the same shape and the same redaction.

Redaction works on keys and SecretStr values, not on free text: pass sensitive
data as a named field, never inside the event message or an exception's text.
"""

import logging
import sys
from collections.abc import Mapping
from typing import Any, TextIO

import structlog
from pydantic import SecretStr
from structlog.typing import EventDict, Processor, WrappedLogger

from n2watch.core.settings import Settings

REDACTED = "[redacted]"

# A value is removed when its key contains any of these, in any letter case.
# This errs towards hiding: `token_count` and `transcript_id` are hidden too, so
# name such fields without these words (`aligned_unit_count`, `video_id`).
SENSITIVE_KEY_PARTS = (
    "password",
    "token",
    "secret",
    "authorization",
    "cookie",
    "webhook",
    "email",
    "database_url",
    "transcript",
)


def redact_sensitive_values(_: WrappedLogger, __: str, event: EventDict) -> EventDict:
    """Replace the values of sensitive keys, and any SecretStr, at any depth."""
    return _redact_mapping(event)


def _redact_mapping(mapping: Mapping[Any, Any]) -> dict[Any, Any]:
    return {key: REDACTED if _is_sensitive(key) else _redact(item) for key, item in mapping.items()}


def _redact(value: Any) -> Any:
    if isinstance(value, SecretStr):
        return REDACTED
    if isinstance(value, Mapping):
        return _redact_mapping(value)
    if isinstance(value, list | tuple):
        return [_redact(item) for item in value]
    return value


def _is_sensitive(key: object) -> bool:
    return isinstance(key, str) and any(part in key.lower() for part in SENSITIVE_KEY_PARTS)


def configure_logging(settings: Settings, stream: TextIO = sys.stderr) -> None:
    """Send every log record, ours and the libraries', to `stream` in the configured format."""
    shared_processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
        structlog.processors.format_exc_info,
        redact_sensitive_values,
    ]
    renderer: Processor = (
        structlog.processors.JSONRenderer()
        if settings.log_format == "json"
        else structlog.dev.ConsoleRenderer()
    )

    structlog.configure(
        processors=[*shared_processors, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
    )

    handler = logging.StreamHandler(stream)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared_processors,
            processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, renderer],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(settings.log_level)

    # Uvicorn gives its loggers handlers and levels of their own; send their
    # records to ours, at the configured level.
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True
        uvicorn_logger.setLevel(logging.NOTSET)
    # Uvicorn's access line includes the query string, which can carry search
    # text; the application writes its own (core/request_context.py).
    logging.getLogger("uvicorn.access").disabled = True
    # httpx2 logs each request's full address at INFO, and httpcore2 its
    # connections at DEBUG. A Telegram address holds the bot token and a
    # webhook address is itself the secret (spec §17.8, ADR-0012).
    for name in ("httpx2", "httpcore2"):
        logging.getLogger(name).setLevel(logging.WARNING)
