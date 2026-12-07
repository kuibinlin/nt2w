"""The API serves no documentation pages and no schema route (see main.py)."""

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from n2watch.core.settings import Settings
from n2watch.main import create_app
from tests.conftest import UNREACHABLE_DATABASE_URL


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_documentation_routes_do_not_exist(path: str) -> None:
    # The engine connects lazily, so no database is needed for a 404.
    app = create_app(Settings(database_url=SecretStr(UNREACHABLE_DATABASE_URL)))

    with TestClient(app) as client:
        assert client.get(path).status_code == 404
