"""WI-006 C9: a state-changing request a browser makes for another site is refused."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from n2watch.core.settings import Settings
from n2watch.main import create_app
from tests.conftest import UNREACHABLE_DATABASE_URL


@pytest.fixture
def client() -> Iterator[TestClient]:
    app: FastAPI = create_app(Settings(database_url=SecretStr(UNREACHABLE_DATABASE_URL)))

    @app.post("/test/change", status_code=204)
    async def change() -> None:
        return None

    @app.get("/test/read", status_code=204)
    async def read() -> None:
        return None

    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize(
    "headers",
    [
        {"sec-fetch-site": "cross-site", "origin": "https://evil.example"},
        {"sec-fetch-site": "same-site", "origin": "https://other.n2watch.example"},
        # Plain HTTP: no Sec-Fetch-Site, and an Origin that is not this site.
        {"origin": "http://evil.example", "x-forwarded-host": "n2watch.lan:3000"},
        {"origin": "null", "x-forwarded-host": "n2watch.lan:3000"},
        {"origin": "http://evil.example"},
    ],
)
def test_a_change_from_another_site_is_refused(client: TestClient, headers: dict[str, str]) -> None:
    response = client.post("/test/change", headers=headers)

    assert response.status_code == 403
    assert response.json()["code"] == "cross_site_request"


@pytest.mark.parametrize(
    "headers",
    [
        {"sec-fetch-site": "same-origin", "origin": "http://127.0.0.1:3000"},
        {"sec-fetch-site": "none"},
        # Plain HTTP: no Sec-Fetch-Site, and an Origin that is this site.
        {"origin": "http://n2watch.lan:3000", "x-forwarded-host": "n2watch.lan:3000"},
        {"origin": "http://testserver"},
        {},
    ],
)
def test_a_change_from_this_site_the_user_or_a_non_browser_passes(
    client: TestClient, headers: dict[str, str]
) -> None:
    assert client.post("/test/change", headers=headers).status_code == 204


def test_reading_is_never_refused(client: TestClient) -> None:
    response = client.get("/test/read", headers={"sec-fetch-site": "cross-site"})

    assert response.status_code == 204
