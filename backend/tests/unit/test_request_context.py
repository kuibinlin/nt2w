"""WI-002 C2, C3 and C5: request IDs on every line of a request, and one access line."""

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from n2watch.core.request_context import REQUEST_ID_HEADER, request_id_from
from n2watch.core.settings import Settings
from n2watch.main import create_app
from tests.conftest import UNREACHABLE_DATABASE_URL, CapturedLogs


def _client() -> TestClient:
    return TestClient(create_app(Settings(database_url=SecretStr(UNREACHABLE_DATABASE_URL))))


def test_a_well_formed_incoming_request_id_is_kept() -> None:
    assert request_id_from("abc-123_DEF.4") == "abc-123_DEF.4"


@pytest.mark.parametrize(
    "header_value",
    [None, "", "x" * 65, "has space", "line\nbreak", 'quote"d', "semi;colon"],
)
def test_a_missing_or_malformed_request_id_is_replaced(header_value: str | None) -> None:
    request_id = request_id_from(header_value)

    assert request_id != header_value
    assert request_id_from(request_id) == request_id


def test_every_line_of_a_request_carries_its_id_and_the_response_returns_it(
    captured_logs: CapturedLogs,
) -> None:
    # /health with no database logs a warning inside the request, then the access line.
    with _client() as client:
        response = client.get("/health")

    request_id = response.headers[REQUEST_ID_HEADER]
    request_lines = [line for line in captured_logs.lines() if "request_id" in line]
    assert [line["event"] for line in request_lines] == ["database health check failed", "request"]
    assert {line["request_id"] for line in request_lines} == {request_id}


def test_one_access_line_per_request_without_the_query_string(captured_logs: CapturedLogs) -> None:
    with _client() as client:
        client.get("/health?q=private-search-text", headers={REQUEST_ID_HEADER: "given-id"})

    access_lines = [line for line in captured_logs.lines() if line["event"] == "request"]
    assert len(access_lines) == 1
    [access] = access_lines
    assert access["request_id"] == "given-id"
    assert (access["method"], access["path"], access["status"]) == ("GET", "/health", 503)
    assert isinstance(access["duration_ms"], int)
    assert "private-search-text" not in captured_logs.text()
