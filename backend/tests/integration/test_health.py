"""WI-001 C2 and C3: /health reports whether the database answers, and never hangs."""

import socket
import time

from fastapi.testclient import TestClient
from pydantic import SecretStr

from n2watch.core.settings import Settings
from n2watch.health.routes import DATABASE_CHECK_TIMEOUT_SECONDS
from n2watch.main import create_app


def _get_health(database_url: str) -> tuple[int, object, float]:
    app = create_app(Settings(database_url=SecretStr(database_url)))
    started = time.monotonic()
    with TestClient(app) as client:
        response = client.get("/health")
    return response.status_code, response.json(), time.monotonic() - started


def test_health_is_ok_when_the_database_answers(empty_database_url: str) -> None:
    status_code, body, _ = _get_health(empty_database_url)

    assert status_code == 200
    assert body == {"status": "ok", "database": "ok"}


def test_health_is_unavailable_when_the_database_refuses_connections() -> None:
    # Port 1 on this machine has nothing listening: the connection is refused at once.
    status_code, body, _ = _get_health("postgresql+psycopg://n2watch@127.0.0.1:1/n2watch")

    assert status_code == 503
    assert body == {"status": "unavailable", "database": "unavailable"}


def test_health_gives_up_on_a_database_that_never_answers() -> None:
    # The operating system accepts the connection on this socket's behalf, but
    # nothing ever reads from it or answers, so only the check's own timeout ends it.
    with socket.create_server(("127.0.0.1", 0)) as silent_server:
        port = silent_server.getsockname()[1]
        status_code, body, elapsed_seconds = _get_health(
            f"postgresql+psycopg://n2watch@127.0.0.1:{port}/n2watch"
        )

    assert status_code == 503
    assert body == {"status": "unavailable", "database": "unavailable"}
    assert DATABASE_CHECK_TIMEOUT_SECONDS <= elapsed_seconds < DATABASE_CHECK_TIMEOUT_SECONDS + 1
