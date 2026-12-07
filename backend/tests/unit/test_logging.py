"""WI-002 C1 and C4: log lines are JSON objects, and secrets never reach them."""

import logging
from datetime import datetime, timedelta

import pytest
import structlog
from pydantic import SecretStr

from tests.conftest import CapturedLogs


def test_each_line_is_a_json_object_with_timestamp_level_logger_and_event(
    captured_logs: CapturedLogs,
) -> None:
    structlog.stdlib.get_logger("n2watch.example").info("something happened", count=2)

    [line] = captured_logs.lines()
    assert line["event"] == "something happened"
    assert line["level"] == "info"
    assert line["logger"] == "n2watch.example"
    assert line["count"] == 2
    assert datetime.fromisoformat(line["timestamp"]).utcoffset() == timedelta(0)


def test_standard_library_records_get_the_same_shape(captured_logs: CapturedLogs) -> None:
    logging.getLogger("uvicorn.error").warning("from uvicorn")

    [line] = captured_logs.lines()
    assert line["event"] == "from uvicorn"
    assert line["level"] == "warning"
    assert line["logger"] == "uvicorn.error"


@pytest.mark.parametrize(
    "key",
    [
        "password",
        "session_token",
        "client_secret",
        "Authorization",
        "cookie",
        "webhook_url",
        "email",
        "database_url",
        "transcript_text",
    ],
)
def test_values_under_sensitive_keys_are_redacted(captured_logs: CapturedLogs, key: str) -> None:
    structlog.stdlib.get_logger("n2watch.example").info("attempt", **{key: "sensitive-value"})

    assert "sensitive-value" not in captured_logs.text()
    assert captured_logs.lines()[0][key] == "[redacted]"


def test_redaction_reaches_nested_values_and_secret_strings(captured_logs: CapturedLogs) -> None:
    structlog.stdlib.get_logger("n2watch.example").info(
        "attempt",
        destination={"webhook_url": "webhook-value", "platform": "slack"},
        recipients=[{"email": "email-value"}],
        database=SecretStr("secret-value"),
    )

    for value in ("webhook-value", "email-value", "secret-value"):
        assert value not in captured_logs.text()
    [line] = captured_logs.lines()
    assert line["destination"] == {"webhook_url": "[redacted]", "platform": "slack"}


def test_uvicorn_access_lines_are_not_written(captured_logs: CapturedLogs) -> None:
    """WI-002 C5: they include the query string; the application writes its own line."""
    logging.getLogger("uvicorn.access").info('127.0.0.1 - "GET /health?q=private HTTP/1.1" 200')

    assert captured_logs.text() == ""


def test_the_configured_level_applies_to_uvicorn(captured_logs: CapturedLogs) -> None:
    logging.getLogger("uvicorn.error").debug("below INFO")

    assert captured_logs.text() == ""
