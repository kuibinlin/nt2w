"""WI-003: every error is an RFC 9457 problem, with a stable code and the request ID."""

from collections.abc import AsyncIterator, Iterator
from http import HTTPStatus

import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr

from n2watch.core.problems import PROBLEM_MEDIA_TYPE, ProblemCode, ProblemError
from n2watch.core.request_context import REQUEST_ID_HEADER
from n2watch.core.settings import Settings
from n2watch.main import create_app
from tests.conftest import UNREACHABLE_DATABASE_URL, CapturedLogs


class Signup(BaseModel):
    username: str
    password: str


@pytest.fixture
def client() -> Iterator[TestClient]:
    """The real application, plus routes that fail in each way a route can."""
    app: FastAPI = create_app(Settings(database_url=SecretStr(UNREACHABLE_DATABASE_URL)))

    @app.post("/test/signup")
    async def signup(signup: Signup, limit: int = 10) -> dict[str, str]:
        return {"username": signup.username}

    @app.get("/test/missing")
    async def missing() -> None:
        raise ProblemError(HTTPStatus.NOT_FOUND, ProblemCode.NOT_FOUND, "No such channel.")

    @app.get("/test/crash")
    async def crash() -> None:
        raise RuntimeError("internal detail: /srv/secret/path")

    @app.get("/test/crash-while-streaming")
    async def crash_while_streaming() -> StreamingResponse:
        async def lines() -> AsyncIterator[str]:
            yield "first line\n"
            raise RuntimeError("failed half way")

        return StreamingResponse(lines())

    with TestClient(app) as test_client:
        yield test_client


def test_an_unknown_address_is_a_not_found_problem(client: TestClient) -> None:
    response = client.get("/no/such/thing")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    body = response.json()
    assert body == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "detail": "Nothing exists at this address.",
        "code": "not_found",
        "request_id": response.headers[REQUEST_ID_HEADER],
    }


def test_a_wrong_method_is_a_method_not_allowed_problem(client: TestClient) -> None:
    response = client.delete("/health")

    assert response.status_code == 405
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert response.json()["code"] == "method_not_allowed"
    assert response.headers["allow"] == "GET"


def test_a_body_that_cannot_be_parsed_is_a_bad_request_problem(client: TestClient) -> None:
    response = client.post(
        "/test/signup", content=b"\xff", headers={"content-type": "application/json"}
    )

    assert response.status_code == 400
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert response.json()["code"] == "bad_request"


def test_a_raised_problem_error_keeps_its_status_code_and_detail(client: TestClient) -> None:
    response = client.get("/test/missing")

    assert response.status_code == 404
    assert (response.json()["code"], response.json()["detail"]) == ("not_found", "No such channel.")


def test_invalid_input_lists_each_field_without_repeating_the_input(client: TestClient) -> None:
    response = client.post(
        "/test/signup?limit=many-secret", json={"username": "alice", "password": ["hunter2-secret"]}
    )

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_failed"
    assert [error["field"] for error in body["errors"]] == ["query.limit", "body.password"]
    assert "hunter2-secret" not in response.text
    assert "many-secret" not in response.text


def test_an_unexpected_failure_is_logged_with_its_request_id_and_hidden_from_the_client(
    client: TestClient, captured_logs: CapturedLogs
) -> None:
    response = client.get("/test/crash", headers={REQUEST_ID_HEADER: "crash-1"})

    assert response.status_code == 500
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert response.json()["code"] == "internal_error"
    assert response.json()["request_id"] == "crash-1"
    assert response.headers[REQUEST_ID_HEADER] == "crash-1"
    assert "/srv/secret/path" not in response.text
    [error_line] = [line for line in captured_logs.lines() if line["event"] == "unhandled error"]
    assert error_line["request_id"] == "crash-1"
    assert "RuntimeError" in error_line["exception"]
    [access_line] = [line for line in captured_logs.lines() if line["event"] == "request"]
    assert access_line["status"] == 500


def test_a_failure_after_the_response_has_started_is_logged_once_with_its_request_id(
    client: TestClient, captured_logs: CapturedLogs
) -> None:
    # Too late for a problem: the status line is sent. The exception goes on to
    # the server, which closes the connection (and logs it again, outside the request).
    with pytest.raises(RuntimeError, match="failed half way"):
        client.get("/test/crash-while-streaming", headers={REQUEST_ID_HEADER: "stream-1"})

    [error_line] = [line for line in captured_logs.lines() if line["event"] == "unhandled error"]
    assert error_line["request_id"] == "stream-1"
