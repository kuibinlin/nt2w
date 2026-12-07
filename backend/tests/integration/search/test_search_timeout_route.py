"""WI-020 C6 through the API: a search past its time limit is answered 503 `search_timed_out`."""

import pytest
from sqlalchemy import create_engine, text

from n2watch.core.settings import Settings
from tests.integration.conftest import TwoUsers


@pytest.fixture
def api_settings(api_settings: Settings) -> Settings:
    """The API's settings with the shortest time limit a search may have."""
    return api_settings.model_copy(update={"search_timeout_ms": 100})


def test_c6_a_search_past_its_time_limit_is_answered_as_too_slow(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        with engine.connect() as connection, connection.begin():
            # The search waits on this lock until its statement timeout passes.
            connection.execute(text("LOCK TABLE videos IN ACCESS EXCLUSIVE MODE"))
            response = two_users.first.get("/search", params={"q": "sing"})
    finally:
        engine.dispose()

    assert response.status_code == 503
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "search_timed_out"
