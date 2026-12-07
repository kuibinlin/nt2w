"""WI-002 C1 and C4: log lines are JSON objects, and secrets never reach them."""

import logging
from datetime import datetime, timedelta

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


def test_sensitive_values_are_redacted_at_any_depth(captured_logs: CapturedLogs) -> None:
    structlog.stdlib.get_logger("n2watch.example").info(
        "attempt",
        password="pw-value",
        session_token="token-value",
        Authorization="authorization-value",
        destination={"webhook_url": "webhook-value", "platform": "slack"},
        recipients=[{"email": "email-value"}],
        transcript_text="transcript-value",
        database=SecretStr("secret-value"),
    )

    output = captured_logs.text()
    for value in ("pw-value", "token-value", "authorization-value", "webhook-value"):
        assert value not in output
    for value in ("email-value", "transcript-value", "secret-value"):
        assert value not in output
    [line] = captured_logs.lines()
    assert line["destination"] == {"webhook_url": "[redacted]", "platform": "slack"}


def test_http_clients_do_not_log_request_urls(captured_logs: CapturedLogs) -> None:
    logging.getLogger("httpx").info("HTTP Request: POST https://hooks.example/T0/secret-path")

    assert captured_logs.text() == ""


def test_uvicorn_access_lines_are_not_written(captured_logs: CapturedLogs) -> None:
    """WI-002 C5: they include the query string; the application writes its own line."""
    logging.getLogger("uvicorn.access").info('127.0.0.1 - "GET /health?q=private HTTP/1.1" 200')

    assert captured_logs.text() == ""
