"""WI-029 C8: per-client limits on sign-in, registration and search, counted in a real Redis (ADR-0020).

The API here trusts one proxy in front of it, so each test plays clients of
its own by the address that proxy appends to `X-Forwarded-For`: addresses in
a /64 no other test uses, so that tests sharing the Redis never share a count.
"""

import asyncio
import uuid
from collections.abc import Iterator
from http import HTTPStatus

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from redis.asyncio import Redis

from nt2w.core.client_address import client_address
from nt2w.core.client_limits import KEY_PREFIX, LimitedRequest
from nt2w.core.settings import Settings
from nt2w.main import create_app
from tests.integration.accounts_support import add_user
from tests.integration.conftest import FakeChannelResolver, SignedInUser, TwoUsers

LIMIT = 2


def new_client_address() -> str:
    """An address in a /64 network no other test uses."""
    network = uuid.uuid4().hex
    return f"2001:db8:{network[:4]}:{network[4:8]}::1"


@pytest.fixture
def limited_settings(api_settings: Settings, redis_server_url: str) -> Settings:
    return api_settings.model_copy(
        update={
            "redis_url": SecretStr(redis_server_url),
            "trusted_proxy_hops": 1,
            "self_registration": True,
            "sign_in_client_limit": LIMIT,
            "registration_client_limit": LIMIT,
            "search_client_limit": LIMIT,
        }
    )


@pytest.fixture
def limited_client(
    limited_settings: Settings, channel_resolver: FakeChannelResolver
) -> Iterator[TestClient]:
    with TestClient(create_app(limited_settings, channel_resolver=channel_resolver)) as client:
        yield client


def sign_in(client: TestClient, address: str, username: str) -> httpx2.Response:
    return client.post(
        "/auth/login",
        json={"username": username, "password": "wrong password"},
        headers={"x-forwarded-for": address},
    )


def assert_refused_for_a_while(
    response: httpx2.Response, counted_as: str, window_minutes: int
) -> None:
    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    problem = response.json()
    assert problem["code"] == "too_many_requests"
    assert problem["detail"].startswith(f"Too many {counted_as} from your network just now.")
    assert response.headers["content-type"] == "application/problem+json"
    assert 1 <= int(response.headers["retry-after"]) <= window_minutes * 60


def test_c8_sign_ins_past_the_limit_are_refused_for_that_client_only(
    limited_client: TestClient,
) -> None:
    client, other_client = new_client_address(), new_client_address()

    # Different usernames each time: the per-username limit would not stop this.
    answers = [sign_in(limited_client, client, f"guess{n}").status_code for n in range(LIMIT)]
    refused = sign_in(limited_client, client, "guess-again")

    assert answers == [HTTPStatus.UNAUTHORIZED] * LIMIT
    assert_refused_for_a_while(refused, "sign-in attempts", window_minutes=15)
    assert sign_in(limited_client, other_client, "guess0").status_code == HTTPStatus.UNAUTHORIZED


def test_c8_a_client_writing_other_addresses_before_the_proxys_is_still_counted(
    limited_client: TestClient,
) -> None:
    client = new_client_address()

    answers = [
        sign_in(limited_client, f"{new_client_address()}, {client}", "guess").status_code
        for _ in range(LIMIT + 1)
    ]

    assert answers[-1] == HTTPStatus.TOO_MANY_REQUESTS


def test_c8_requests_for_an_account_past_the_limit_are_refused(
    limited_client: TestClient,
) -> None:
    client = new_client_address()

    def ask(number: int) -> httpx2.Response:
        return limited_client.post(
            "/auth/register",
            json={
                "username": f"newcomer{number}",
                "email": f"newcomer{number}@example.org",
                "password": "a long enough password",
            },
            headers={"x-forwarded-for": client},
        )

    answers = [ask(number).status_code for number in range(LIMIT)]

    assert answers == [HTTPStatus.NO_CONTENT] * LIMIT
    assert_refused_for_a_while(ask(LIMIT), "requests for an account", window_minutes=60)


def test_c8_searches_past_the_limit_are_refused(
    limited_client: TestClient, two_users: TwoUsers
) -> None:
    user = SignedInUser(two_users.first.id, "first", two_users.first.session_token, limited_client)
    client = new_client_address()

    def search() -> httpx2.Response:
        return user.get("/search", params={"q": "sing"}, headers={"x-forwarded-for": client})

    answers = [search().status_code for _ in range(LIMIT)]

    assert answers == [HTTPStatus.OK] * LIMIT
    assert_refused_for_a_while(search(), "searches", window_minutes=1)


def test_c8_once_the_window_has_passed_the_client_is_admitted_again(
    limited_client: TestClient, redis_server_url: str
) -> None:
    client = new_client_address()
    for _ in range(LIMIT):
        sign_in(limited_client, client, "guess")
    assert sign_in(limited_client, client, "guess").status_code == HTTPStatus.TOO_MANY_REQUESTS

    key = f"{KEY_PREFIX}:{LimitedRequest.SIGN_IN}:{client_address(None, [client], 1)}"

    async def end_the_window() -> None:
        # As if the window's minutes had passed: its counter expires now.
        redis = Redis.from_url(redis_server_url)
        try:
            assert await redis.pexpire(key, 1)
            async with asyncio.timeout(10):
                while await redis.exists(key):
                    await asyncio.sleep(0.01)
        finally:
            await redis.aclose()

    asyncio.run(end_the_window())

    assert sign_in(limited_client, client, "guess").status_code == HTTPStatus.UNAUTHORIZED


def test_c8_the_per_username_limit_still_holds_under_the_per_client_one(
    limited_settings: Settings, channel_resolver: FakeChannelResolver
) -> None:
    add_user(limited_settings, "target")
    settings = limited_settings.model_copy(
        update={"sign_in_client_limit": 100, "login_failure_limit": 2}
    )

    with TestClient(create_app(settings, channel_resolver=channel_resolver)) as client:
        # A different client each time: only the username is the same.
        answers = [sign_in(client, new_client_address(), "target") for _ in range(3)]

    assert answers[-1].status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert answers[-1].json()["code"] == "too_many_attempts"


def test_c8_with_no_trusted_proxy_a_forged_header_does_not_make_a_new_client(
    limited_settings: Settings, channel_resolver: FakeChannelResolver
) -> None:
    settings = limited_settings.model_copy(update={"trusted_proxy_hops": 0})

    with TestClient(create_app(settings, channel_resolver=channel_resolver)) as client:
        answers = [
            sign_in(client, new_client_address(), "guess").status_code for _ in range(LIMIT + 1)
        ]

    # Every request came from the one peer, the test client, whatever it wrote.
    assert answers == [HTTPStatus.UNAUTHORIZED] * LIMIT + [HTTPStatus.TOO_MANY_REQUESTS]
