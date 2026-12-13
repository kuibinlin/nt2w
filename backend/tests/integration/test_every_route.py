"""WI-028 C1 to C5: every route the API registers is classified, and keeps the protection its class promises.

The tests ask the application which routes it has, so a route added without a
line in `ROUTES` fails `test_c1_every_registered_route_is_classified`. To
classify a new route, add one line:

    ("GET", "/things/{thing_id}"): Route(USER, names=Names.THING),

- `access` is who may use it: `PUBLIC` (anyone, signed in or not), `SIGNED_IN`
  (any signed-in account, even one that must still change its password),
  `USER` (a signed-in account with its own password; most routes), `ADMIN`,
  or `ADMIN_OR_TOKEN` (an administrator, or the operator's bearer token).
- `names` is what the route's ID names, when it takes one outside the
  administration routes: a path parameter, or a query or body field named
  `channel` or ending in `_id`. C1 fails until it is said. An ID under another
  name, or nested in the body, is not noticed: name it here by hand. A new
  kind of thing needs a member of `Names`, a line in `owners_things` making one
  for the first user, and a line in `NOTHING_BY` naming none, so that C5 can
  aim the second user at it.
- `body` and `query` make an otherwise valid request; `THEIRS` marks where the
  ID goes when it is not in the path.

Every other promise follows from the class: C2 (no session, 401), C3 (not an
administrator, 403; a password still to change, 403), C4 (every POST, PUT,
PATCH and DELETE refuses another site) and C5 (someone else's is answered as
missing, and no list, search or setting read shows it). A route whose
protection is deliberately different (a bearer token, say) needs a class of
its own here, with the test of its promise.
"""

import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum, auto
from http import HTTPStatus
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from pydantic import SecretStr

from nt2w.accounts.sessions import SESSION_COOKIE
from nt2w.accounts.tables import UserRole
from nt2w.core.settings import Settings
from nt2w.main import create_app
from tests.integration.accounts_support import run_sql
from tests.integration.conftest import (
    FakeChannelResolver,
    FakePlatforms,
    SignedInUser,
    sign_in_new_user,
)
from tests.integration.library_support import (
    FIRSTS,
    FIRSTS_CHANNEL,
    MISSING_VIDEO,
    TwoUserLibrary,
    without_request_id,
)
from tests.integration.notifications.test_notification_destinations import DESTINATIONS


class Access(Enum):
    PUBLIC = auto()
    SIGNED_IN = auto()
    USER = auto()
    ADMIN = auto()
    ADMIN_OR_TOKEN = auto()
    """An administrator's session, or `Authorization: Bearer <NT2W_METRICS_TOKEN>` when it is set."""


PUBLIC, SIGNED_IN, USER, ADMIN = Access.PUBLIC, Access.SIGNED_IN, Access.USER, Access.ADMIN
ADMIN_OR_TOKEN = Access.ADMIN_OR_TOKEN


class Names(Enum):
    """What a route's ID can name: one user's own thing, or shared content only some users may see."""

    SUBSCRIPTION = auto()
    DESTINATION = auto()
    SYNC_REQUEST = auto()
    VIDEO = auto()
    CHANNEL = auto()
    ANY_YOUTUBE_CHANNEL = auto()
    """A channel to follow, by its link: anyone may name any, so C5 has nothing to try."""


THEIRS = "<the ID the route names>"
A_FEW_DAYS_AGO = (datetime.now(UTC) - timedelta(days=2)).date().isoformat()


@dataclass(frozen=True)
class Route:
    access: Access
    names: Names | None = None
    body: dict[str, object] | None = None
    query: dict[str, str] | None = None


ROUTES: dict[tuple[str, str], Route] = {
    # Health, and what a person does before they have a session.
    ("GET", "/health"): Route(PUBLIC),
    ("GET", "/auth/registration"): Route(PUBLIC),
    ("POST", "/auth/register"): Route(PUBLIC),
    ("POST", "/auth/login"): Route(PUBLIC),
    ("POST", "/auth/logout"): Route(PUBLIC),
    # What an account whose password an administrator chose may still do.
    ("GET", "/me"): Route(SIGNED_IN),
    ("POST", "/auth/password"): Route(SIGNED_IN),
    # Each user's own things.
    ("GET", "/subscriptions"): Route(USER),
    ("POST", "/subscriptions"): Route(
        USER, names=Names.ANY_YOUTUBE_CHANNEL, body={"channel": "UCabcdefghijklmnopqrstuv"}
    ),
    ("PATCH", "/subscriptions/{subscription_id}"): Route(
        USER, names=Names.SUBSCRIPTION, body={"enabled": False}
    ),
    ("DELETE", "/subscriptions/{subscription_id}"): Route(USER, names=Names.SUBSCRIPTION),
    ("POST", "/subscriptions/{subscription_id}/first-sync"): Route(USER, names=Names.SUBSCRIPTION),
    ("GET", "/notification-destinations"): Route(USER),
    ("POST", "/notification-destinations"): Route(
        USER, body={"platform": "slack", "name": "Slack", "fields": DESTINATIONS["slack"]}
    ),
    ("PATCH", "/notification-destinations/{destination_id}"): Route(
        USER, names=Names.DESTINATION, body={"enabled": False}
    ),
    ("DELETE", "/notification-destinations/{destination_id}"): Route(USER, names=Names.DESTINATION),
    ("POST", "/notification-destinations/{destination_id}/test"): Route(
        USER, names=Names.DESTINATION
    ),
    ("GET", "/schedule"): Route(USER),
    ("PUT", "/schedule"): Route(
        USER, body={"check_times": [], "interval_minutes": None, "enabled": False}
    ),
    ("GET", "/sync-requests"): Route(USER),
    ("POST", "/sync-requests"): Route(
        USER,
        names=Names.SUBSCRIPTION,
        body={"from_date": A_FEW_DAYS_AGO, "to_date": A_FEW_DAYS_AGO, "subscription_id": THEIRS},
    ),
    ("GET", "/sync-requests/{request_id}"): Route(USER, names=Names.SYNC_REQUEST),
    ("GET", "/preferences"): Route(USER),
    ("PUT", "/preferences"): Route(USER, body={"timezone": "Asia/Singapore"}),
    # Shared content, which each user sees only from the channels they follow (FR-02).
    ("GET", "/feed"): Route(USER),
    ("GET", "/videos"): Route(USER, names=Names.CHANNEL, query={"channel": THEIRS}),
    ("GET", "/videos/{youtube_video_id}"): Route(USER, names=Names.VIDEO),
    ("GET", "/videos/{youtube_video_id}/transcript"): Route(USER, names=Names.VIDEO),
    ("GET", "/search"): Route(USER, names=Names.CHANNEL, query={"q": "新加坡", "channel": THEIRS}),
    # Administration: an administrator may name any account.
    ("GET", "/admin/accounts"): Route(ADMIN),
    ("POST", "/admin/accounts"): Route(
        ADMIN, body={"username": "made", "email": "made@example.org"}
    ),
    ("POST", "/admin/accounts/{account_id}/approve"): Route(ADMIN),
    ("POST", "/admin/accounts/{account_id}/reject"): Route(ADMIN),
    ("POST", "/admin/accounts/{account_id}/suspend"): Route(ADMIN),
    ("POST", "/admin/accounts/{account_id}/reactivate"): Route(ADMIN),
    ("PUT", "/admin/accounts/{account_id}/role"): Route(ADMIN, body={"role": "admin"}),
    ("POST", "/admin/accounts/{account_id}/reset-password"): Route(ADMIN),
    ("GET", "/admin/jobs"): Route(ADMIN),
    # Operations: Prometheus scrapes with the operator's token.
    ("GET", "/metrics"): Route(ADMIN_OR_TOKEN),
    # Shared content no one follows any more.
    ("GET", "/admin/unreferenced-channels"): Route(ADMIN),
    ("DELETE", "/admin/unreferenced-channels/{channel_id}"): Route(ADMIN),
}

STATE_CHANGING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
ACCESS_REFUSALS = frozenset({"not_authenticated", "not_permitted", "password_change_required"})


# Reading the application's routes.


def registered_routes(app: FastAPI) -> set[tuple[str, str]]:
    """Every (method, path) the application answers, read the way FastAPI itself walks its routes.

    Something mounted rather than routed (it has no methods) is listed as
    "ANY", so that it too must be classified.
    """
    return {
        (method, route.path_format)
        for route in iter_route_contexts(app.routes)
        if route.path_format is not None
        for method in route.methods or {"ANY"}
    }


def naming_parameters(app: FastAPI, method: str, path: str) -> list[str]:
    """The route's parameters that name something: in its path, or a query or body field named so."""
    in_path = re.findall(r"\{(\w+)", path)
    operation = app.openapi()["paths"].get(path, {}).get(method.lower(), {})
    in_query = [
        parameter["name"]
        for parameter in operation.get("parameters", [])
        if parameter["in"] == "query"
    ]
    body = operation.get("requestBody", {}).get("content", {}).get("application/json", {})
    reference = body.get("schema", {}).get("$ref", "")
    in_body = list(
        app.openapi()["components"]["schemas"]
        .get(reference.rsplit("/", 1)[-1], {})
        .get("properties", {})
    )
    return in_path + [
        name for name in in_query + in_body if name == "channel" or name.endswith("_id")
    ]


def unclassified(table: dict[tuple[str, str], Route], app: FastAPI) -> list[tuple[str, str]]:
    return sorted(registered_routes(app) - table.keys())


def unnamed(table: dict[tuple[str, str], Route], app: FastAPI) -> list[tuple[str, str]]:
    """Routes outside administration that take an ID without saying what it names, or the reverse."""
    return sorted(
        (method, path)
        for (method, path), route in table.items()
        if (method, path) in registered_routes(app)
        and route.access not in (ADMIN, ADMIN_OR_TOKEN)
        and bool(naming_parameters(app, method, path)) != (route.names is not None)
    )


def app_without_database() -> FastAPI:
    """The whole API, for reading its routes: nothing connects to this address."""
    return create_app(
        Settings(database_url=SecretStr("postgresql+psycopg://nobody@127.0.0.1:9/nothing"))
    )


# Sending a route's request.


def send(
    client: TestClient,
    method: str,
    path: str,
    named_id: str,
    token: str | None = None,
    headers: dict[str, str] | None = None,
) -> httpx2.Response:
    """The route's request, otherwise valid, naming `named_id`, holding exactly this session."""
    route = ROUTES[(method, path)]

    def placed(values: dict[str, Any] | None) -> dict[str, Any] | None:
        if values is None:
            return None
        return {key: named_id if value == THEIRS else value for key, value in values.items()}

    all_headers = dict(headers or {})
    if token is not None:
        all_headers["cookie"] = f"{SESSION_COOKIE}={token}"
    return client.request(
        "GET" if method == "ANY" else method,
        re.sub(r"\{\w+\}", named_id, path),
        params=placed(route.query),
        json=placed(route.body),
        headers=all_headers,
    )


def problem_code(response: httpx2.Response) -> str | None:
    if not response.headers.get("content-type", "").startswith("application/problem+json"):
        return None
    code: str = response.json()["code"]
    return code


def routes_for(*kinds: Access) -> Iterator[tuple[str, str]]:
    return (key for key, route in sorted(ROUTES.items()) if route.access in kinds)


SOME_ID = str(uuid.uuid4())


# C1: every route is classified, and every ID it takes is named.


def test_c1_every_registered_route_is_classified() -> None:
    app = app_without_database()

    assert unclassified(ROUTES, app) == [], (
        "Classify these routes in ROUTES (see this module's docstring)"
    )
    assert sorted(ROUTES.keys() - registered_routes(app)) == [], (
        "These lines of ROUTES name routes the application no longer has"
    )


def test_c1_every_route_that_takes_an_id_says_what_it_names() -> None:
    assert unnamed(ROUTES, app_without_database()) == [], (
        "Say what each of these routes' IDs names (Route(names=...)), so that C5 aims another "
        "user's ID at it; or remove `names` from a route that takes no ID"
    )


def test_c1_a_route_added_without_a_classification_fails_the_sweep() -> None:
    app = app_without_database()

    @app.get("/things/{thing_id}")
    async def read_thing(thing_id: str) -> None: ...

    @app.delete("/things")
    async def remove_things() -> None: ...

    assert unclassified(ROUTES, app) == [("DELETE", "/things"), ("GET", "/things/{thing_id}")]
    classified_but_not_named = {**ROUTES, ("GET", "/things/{thing_id}"): Route(USER)}
    assert unnamed(classified_but_not_named, app) == [("GET", "/things/{thing_id}")]


# C2: without a live session, only the public routes answer.


@pytest.fixture
def ended_sessions(api_settings: Settings, api_client: TestClient) -> dict[str, str | None]:
    """Session cookies that prove nothing, by how they came to prove nothing."""
    tokens: dict[str, str | None] = {"no cookie": None, "made-up token": "a" * 43}

    signed_out = sign_in_new_user(api_settings, api_client, "signed_out")
    assert signed_out.post("/auth/logout").status_code == HTTPStatus.NO_CONTENT
    tokens["signed out"] = signed_out.session_token

    expired = sign_in_new_user(api_settings, api_client, "expired")
    run_sql(
        api_settings,
        f"UPDATE sessions SET expires_at = now() - interval '1 second' "
        f"WHERE user_id = '{expired.id}'",
    )
    tokens["expired"] = expired.session_token

    # The account's state changed under a live session, without the revocation
    # an administrator's action also makes: the state alone must refuse it.
    for status in ("suspended", "pending", "rejected"):
        user = sign_in_new_user(api_settings, api_client, status)
        run_sql(api_settings, f"UPDATE users SET status = '{status}' WHERE id = '{user.id}'")
        tokens[f"account {status}"] = user.session_token
    return tokens


def test_c2_without_a_live_session_every_route_but_the_public_ones_asks_to_sign_in(
    api_client: TestClient, ended_sessions: dict[str, str | None]
) -> None:
    for kind, token in ended_sessions.items():
        for method, path in routes_for(SIGNED_IN, USER, ADMIN, ADMIN_OR_TOKEN):
            response = send(api_client, method, path, SOME_ID, token)

            assert response.status_code == HTTPStatus.UNAUTHORIZED, (kind, method, path)
            assert problem_code(response) == "not_authenticated", (kind, method, path)


def test_c2_the_public_routes_answer_without_a_session(api_client: TestClient) -> None:
    for method, path in routes_for(PUBLIC):
        response = send(api_client, method, path, SOME_ID)

        assert problem_code(response) not in ACCESS_REFUSALS, (method, path, response.text)


# C3: roles, and the password an administrator chose.


def test_c3_a_regular_user_is_refused_every_administration_route_even_aimed_at_themselves(
    api_settings: Settings, api_client: TestClient
) -> None:
    user = sign_in_new_user(api_settings, api_client, "regular")

    for method, path in routes_for(ADMIN, ADMIN_OR_TOKEN):
        response = send(api_client, method, path, str(user.id), user.session_token)

        assert response.status_code == HTTPStatus.FORBIDDEN, (method, path)
        assert problem_code(response) == "not_permitted", (method, path)

    assert run_sql(api_settings, "SELECT username, role, status FROM users") == [
        ("regular", "user", "active")
    ]
    assert run_sql(api_settings, "SELECT count(*) FROM audit_events") == [(0,)]


def test_c3_an_account_that_must_change_its_password_reaches_only_the_routes_to_do_so(
    api_settings: Settings, api_client: TestClient
) -> None:
    # An administrator, so that a refusal cannot come from the role instead.
    user = sign_in_new_user(
        api_settings, api_client, "temporary", role=UserRole.ADMIN, must_change_password=True
    )

    for method, path in routes_for(USER, ADMIN, ADMIN_OR_TOKEN):
        response = send(api_client, method, path, SOME_ID, user.session_token)

        assert response.status_code == HTTPStatus.FORBIDDEN, (method, path)
        assert problem_code(response) == "password_change_required", (method, path)
    for method, path in routes_for(SIGNED_IN):
        response = send(api_client, method, path, SOME_ID, user.session_token)

        assert problem_code(response) not in ACCESS_REFUSALS, (method, path, response.text)


def test_c3_a_token_route_answers_the_configured_token_only(
    api_settings: Settings,
    api_client: TestClient,
    channel_resolver: FakeChannelResolver,
    fake_platforms: FakePlatforms,
) -> None:
    """A token is checked on its own: a wrong one is refused, and none is accepted while unset."""
    token = "example-metrics-token-0123456789abcdef"  # made up; gitleaks allows this form
    with_token = create_app(
        api_settings.model_copy(update={"metrics_token": SecretStr(token)}),
        channel_resolver=channel_resolver,
        notification_transport=fake_platforms.transport,
    )
    refused = [f"Bearer {token}x", f"Bearer {token[:-1]}", token, "Bearer ", f"Basic {token}"]

    with TestClient(with_token) as client:
        for method, path in routes_for(ADMIN_OR_TOKEN):
            right = send(
                client, method, path, SOME_ID, headers={"authorization": f"Bearer {token}"}
            )
            assert right.status_code == HTTPStatus.OK, (method, path)
            for header in refused:
                response = send(client, method, path, SOME_ID, headers={"authorization": header})

                assert response.status_code == HTTPStatus.UNAUTHORIZED, (method, path, header)
                assert problem_code(response) == "not_authenticated", (method, path, header)
    for method, path in routes_for(ADMIN_OR_TOKEN):
        unset = send(
            api_client, method, path, SOME_ID, headers={"authorization": f"Bearer {token}"}
        )

        assert unset.status_code == HTTPStatus.UNAUTHORIZED, (method, path)


# C4: nothing changes at another site's request.


@pytest.mark.parametrize(
    "headers",
    [
        {"sec-fetch-site": "cross-site"},
        {"sec-fetch-site": "same-site"},
        {"origin": "https://elsewhere.example"},
    ],
    ids=["cross-site", "same-site", "foreign origin"],
)
def test_c4_every_state_changing_route_refuses_a_request_from_another_site(
    api_settings: Settings, api_client: TestClient, headers: dict[str, str]
) -> None:
    # An administrator's session, which every route would otherwise accept.
    administrator = sign_in_new_user(api_settings, api_client, "root", role=UserRole.ADMIN)
    state_changing = [(method, path) for method, path in sorted(ROUTES) if method in STATE_CHANGING]

    for method, path in state_changing:
        response = send(
            api_client, method, path, str(administrator.id), administrator.session_token, headers
        )

        assert response.status_code == HTTPStatus.FORBIDDEN, (method, path)
        assert problem_code(response) == "cross_site_request", (method, path)

    assert administrator.get("/me").status_code == HTTPStatus.OK  # not signed out either
    assert run_sql(api_settings, "SELECT count(*) FROM audit_events") == [(0,)]


# C5: someone else's thing is answered exactly as one that does not exist.


def owners_things(owner: SignedInUser, library: TwoUserLibrary) -> dict[Names, str]:
    """One of each thing a route can name, belonging to (or visible only to) the first user."""
    destination = owner.post(
        "/notification-destinations",
        json={"platform": "slack", "name": "Owner's Slack", "fields": DESTINATIONS["slack"]},
    )
    assert destination.status_code == HTTPStatus.CREATED, destination.text
    subscription = str(library.subscription(owner, FIRSTS_CHANNEL))
    sync_request = owner.post(
        "/sync-requests",
        json={
            "from_date": A_FEW_DAYS_AGO,
            "to_date": A_FEW_DAYS_AGO,
            "subscription_id": subscription,
        },
    )
    assert sync_request.status_code == HTTPStatus.ACCEPTED, sync_request.text
    return {
        Names.SUBSCRIPTION: subscription,
        Names.DESTINATION: destination.json()["id"],
        Names.SYNC_REQUEST: sync_request.json()["id"],
        Names.VIDEO: FIRSTS.youtube_video_id,
        Names.CHANNEL: FIRSTS_CHANNEL,
    }


NOTHING_BY = {
    Names.SUBSCRIPTION: str(uuid.uuid4()),
    Names.DESTINATION: str(uuid.uuid4()),
    Names.SYNC_REQUEST: str(uuid.uuid4()),
    Names.VIDEO: MISSING_VIDEO,
    Names.CHANNEL: "UCnobodysChannel00000000",
}


def owners_view(owner: SignedInUser, things: dict[Names, str]) -> list[object]:
    """Everything the owner can read of their own, to show that nothing changed."""
    paths = [
        "/subscriptions",
        "/notification-destinations",
        "/sync-requests",
        "/schedule",
        "/preferences",
        f"/sync-requests/{things[Names.SYNC_REQUEST]}",
        f"/videos/{things[Names.VIDEO]}",
        f"/videos/{things[Names.VIDEO]}/transcript",
    ]
    responses = [owner.get(path) for path in paths]
    assert all(response.status_code == HTTPStatus.OK for response in responses)
    return [response.json() for response in responses]


def holds_nothing(response: httpx2.Response) -> bool:
    """A 404, or an answer whose every list is empty."""
    if response.status_code == HTTPStatus.NOT_FOUND:
        return True
    lists = [value for value in response.json().values() if isinstance(value, list)]
    return response.status_code == HTTPStatus.OK and bool(lists) and not any(lists)


def test_c5_every_route_answers_another_users_id_exactly_as_one_that_names_nothing(
    two_user_library: TwoUserLibrary, api_client: TestClient, fake_platforms: FakePlatforms
) -> None:
    owner, other = two_user_library.first, two_user_library.second
    things = owners_things(owner, two_user_library)
    before = owners_view(owner, things)
    naming_routes = [
        (key, route.names)
        for key, route in sorted(ROUTES.items())
        if route.names not in (None, Names.ANY_YOUTUBE_CHANNEL)
    ]

    for (method, path), names in naming_routes:
        assert names is not None
        if method == "GET":  # the owner's answer holds something, so holds_nothing can fail
            mine = send(api_client, method, path, things[names], owner.session_token)
            assert mine.status_code == HTTPStatus.OK, (method, path, mine.text)
            assert not holds_nothing(mine), (method, path)
        theirs = send(api_client, method, path, things[names], other.session_token)
        nothing = send(api_client, method, path, NOTHING_BY[names], other.session_token)

        assert holds_nothing(theirs), (method, path, theirs.text)
        assert theirs.status_code == nothing.status_code, (method, path)
        assert without_request_id(theirs) == without_request_id(nothing), (method, path)

    assert owners_view(owner, things) == before
    assert fake_platforms.requests == []


def test_c5_no_read_without_an_id_shows_another_users_things(
    two_user_library: TwoUserLibrary,
) -> None:
    """Lists, the feed, search and settings: what the first user has never reaches the second."""
    owner, other = two_user_library.first, two_user_library.second
    owners_ids = set(owners_things(owner, two_user_library).values())
    reads = [
        (path, route)
        for (method, path), route in sorted(ROUTES.items())
        if method == "GET" and route.access == USER and "{" not in path
    ]

    seen_by_owner: set[str] = set()
    for path, route in reads:
        unfiltered = {key: value for key, value in (route.query or {}).items() if value != THEIRS}
        mine = owner.get(path, params=unfiltered)
        theirs = other.get(path, params=unfiltered)

        assert mine.status_code == theirs.status_code == HTTPStatus.OK, (path, theirs.text)
        seen_by_owner |= {owners_id for owners_id in owners_ids if owners_id in mine.text}
        assert [owners_id for owners_id in owners_ids if owners_id in theirs.text] == [], path

    # Each of the owner's things is in one of these answers, so each check can fail.
    assert seen_by_owner == owners_ids
