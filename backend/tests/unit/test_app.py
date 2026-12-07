"""The API serves no documentation pages and no schema route (see main.py)."""

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from n2watch.core.settings import Settings
from n2watch.main import create_app


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_documentation_routes_do_not_exist(path: str) -> None:
    # The engine connects lazily, so no database is needed for a 404.
    app = create_app(
        Settings(database_url=SecretStr("postgresql+psycopg://n2watch@127.0.0.1:1/n2watch"))
    )

    with TestClient(app) as client:
        assert client.get(path).status_code == 404
