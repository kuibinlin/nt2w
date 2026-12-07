"""WI-010: administrators manage accounts; everyone else is refused; every change is audited.

These were written before the code they test (a risky work item). Each test
drives the real application against a migrated PostgreSQL database, with two
or more people signed in at once, each holding their own session token.
"""

import asyncio
import uuid
from collections.abc import Iterator
from http import HTTPStatus

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from n2watch.accounts import administration, service
from n2watch.accounts.administration import StatusChange
from n2watch.accounts.passwords import PasswordHasher
from n2watch.accounts.sessions import SESSION_COOKIE
from n2watch.accounts.tables import User, UserRole, UserStatus
from n2watch.core.database import create_database_engine
from n2watch.core.settings import Settings
from tests.conftest import CapturedLogs
from tests.integration.accounts_support import (
    PASSWORD,
    account_settings,
    add_user,
    app_client,
    create_administrator,
    me_with,
    run_sql,
    sign_in,
)

NEW_PASSWORD = "a new passphrase of my own"


@pytest.fixture
def settings(migrated_database_url: str) -> Settings:
    return account_settings(migrated_database_url)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    create_administrator(settings)
    yield from app_client(settings)


def session_of(client: TestClient, username: str, password: str = PASSWORD) -> str:
    """Sign in as this person and return their session token, leaving the client holding none."""
    client.cookies.clear()
    response = sign_in(client, username=username, password=password)
    assert response.status_code == HTTPStatus.NO_CONTENT, response.text
    token = client.cookies[SESSION_COOKIE]
    client.cookies.clear()
    return token


def holding(token: str) -> dict[str, str]:
    return {"cookie": f"{SESSION_COOKIE}={token}"}


def account_id(settings: Settings, username: str) -> str:
    [(identifier,)] = run_sql(settings, f"SELECT id FROM users WHERE username = '{username}'")
    return str(identifier)


def status_of(settings: Settings, username: str) -> str:
    [(status,)] = run_sql(settings, f"SELECT status FROM users WHERE username = '{username}'")
    return str(status)


def role_of(settings: Settings, username: str) -> str:
    [(role,)] = run_sql(settings, f"SELECT role FROM users WHERE username = '{username}'")
    return str(role)


def act(
    client: TestClient, token: str, settings: Settings, action: str, username: str
) -> httpx2.Response:
    target = account_id(settings, username)
    return client.post(f"/admin/accounts/{target}/{action}", headers=holding(token))


def set_role(
    client: TestClient, token: str, settings: Settings, username: str, role: str
) -> httpx2.Response:
    target = account_id(settings, username)
    return client.put(f"/admin/accounts/{target}/role", json={"role": role}, headers=holding(token))


def create_account(
    client: TestClient, token: str, username: str, role: str = "user"
) -> httpx2.Response:
    return client.post(
        "/admin/accounts",
        json={"username": username, "email": f"{username}@example.org", "role": role},
        headers=holding(token),
    )


# C1: nobody but an administrator administers


def admin_requests(settings: Settings) -> list[tuple[str, str, dict[str, str] | None]]:
    """Every administrative route, aimed at both the caller's account and the administrator's."""
    requests: list[tuple[str, str, dict[str, str] | None]] = [
        ("GET", "/admin/accounts", None),
        ("POST", "/admin/accounts", {"username": "made", "email": "made@example.org"}),
    ]
    for username in ("alice", "root"):
        target = account_id(settings, username)
        for action in ("approve", "reject", "suspend", "reactivate", "reset-password"):
            requests.append(("POST", f"/admin/accounts/{target}/{action}", None))
        requests.append(("PUT", f"/admin/accounts/{target}/role", {"role": "admin"}))
        requests.append(("PUT", f"/admin/accounts/{target}/role", {"role": "user"}))
    return requests


def test_a_regular_user_is_not_permitted_any_administrative_route(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "alice")
    alice = session_of(client, "alice")

    for method, path, body in admin_requests(settings):
        response = client.request(method, path, json=body, headers=holding(alice))
        assert response.status_code == HTTPStatus.FORBIDDEN, (method, path)
        assert response.json()["code"] == "not_permitted", (method, path)

    assert run_sql(settings, "SELECT username, role, status FROM users ORDER BY username") == [
        ("alice", "user", "active"),
        ("root", "admin", "active"),
    ]
    assert run_sql(settings, "SELECT count(*) FROM audit_events") == [(0,)]
    assert me_with(client, alice).status_code == HTTPStatus.OK


def test_nobody_signed_in_is_asked_to_sign_in_on_every_administrative_route(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "alice")
    client.cookies.clear()

    for method, path, body in admin_requests(settings):
        response = client.request(method, path, json=body)
        assert response.status_code == HTTPStatus.UNAUTHORIZED, (method, path)


def test_a_regular_user_cannot_raise_their_own_role_or_status_through_their_own_routes(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "alice")
    alice = session_of(client, "alice")
    extra = {"role": "admin", "status": "active", "must_change_password": False}

    changed = client.post(
        "/auth/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD, **extra},
        headers=holding(alice),
    )

    # The change itself went through; the extra fields were ignored.
    assert changed.status_code == HTTPStatus.NO_CONTENT
    assert role_of(settings, "alice") == "user"
    assert me_with(client, alice).json()["role"] == "user"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/admin/accounts"),
        ("PUT", "/admin/accounts/00000000-0000-4000-8000-000000000000/role"),
        ("POST", "/auth/password"),
        ("POST", "/auth/register"),
    ],
)
def test_the_new_state_changing_routes_refuse_a_request_from_another_site(
    client: TestClient, method: str, path: str
) -> None:
    root = session_of(client, "root")

    response = client.request(
        method, path, json={}, headers=holding(root) | {"sec-fetch-site": "cross-site"}
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert response.json()["code"] == "cross_site_request"


# C2: only the moves the specification allows


@pytest.mark.parametrize(
    ("action", "before", "after"),
    [
        ("approve", UserStatus.PENDING, "active"),
        ("approve", UserStatus.REJECTED, "active"),
        ("reject", UserStatus.PENDING, "rejected"),
        ("suspend", UserStatus.ACTIVE, "suspended"),
        ("reactivate", UserStatus.SUSPENDED, "active"),
    ],
)
def test_an_allowed_move_changes_the_status(
    settings: Settings, client: TestClient, action: str, before: UserStatus, after: str
) -> None:
    add_user(settings, "alice", before)
    root = session_of(client, "root")

    response = act(client, root, settings, action, "alice")

    assert response.status_code == HTTPStatus.OK, response.text
    assert response.json()["status"] == after
    assert status_of(settings, "alice") == after


@pytest.mark.parametrize(
    ("action", "before"),
    [
        ("approve", UserStatus.ACTIVE),
        ("approve", UserStatus.SUSPENDED),
        ("reject", UserStatus.ACTIVE),
        ("reject", UserStatus.REJECTED),
        ("reject", UserStatus.SUSPENDED),
        ("suspend", UserStatus.PENDING),
        ("suspend", UserStatus.REJECTED),
        ("suspend", UserStatus.SUSPENDED),
        ("reactivate", UserStatus.ACTIVE),
        ("reactivate", UserStatus.PENDING),
        ("reactivate", UserStatus.REJECTED),
    ],
)
def test_any_other_move_is_an_invalid_state_and_changes_nothing(
    settings: Settings, client: TestClient, action: str, before: UserStatus
) -> None:
    add_user(settings, "alice", before)
    root = session_of(client, "root")

    response = act(client, root, settings, action, "alice")

    assert response.status_code == HTTPStatus.CONFLICT
    assert response.json()["code"] == "invalid_state"
    assert status_of(settings, "alice") == before.value
    assert run_sql(settings, "SELECT count(*) FROM audit_events") == [(0,)]


@pytest.mark.parametrize(
    "path",
    [
        "/admin/accounts/00000000-0000-4000-8000-000000000000/approve",
        "/admin/accounts/00000000-0000-4000-8000-000000000000/reset-password",
    ],
)
def test_an_unknown_account_is_not_found(client: TestClient, path: str) -> None:
    root = session_of(client, "root")

    response = client.post(path, headers=holding(root))

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert response.json()["code"] == "not_found"


# C3: suspension and a password reset end every session at once


def test_suspension_ends_every_session_of_the_account(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "alice")
    on_phone = session_of(client, "alice")
    on_desktop = session_of(client, "alice")
    root = session_of(client, "root")

    act(client, root, settings, "suspend", "alice")
    act(client, root, settings, "reactivate", "alice")

    # Active again, yet the sessions stay ended: they were revoked, not just refused.
    assert me_with(client, on_phone).status_code == HTTPStatus.UNAUTHORIZED
    assert me_with(client, on_desktop).status_code == HTTPStatus.UNAUTHORIZED
    assert run_sql(
        settings,
        "SELECT count(*) FROM sessions JOIN users ON users.id = sessions.user_id "
        "WHERE username = 'alice' AND revoked_at IS NULL",
    ) == [(0,)]


def test_a_password_reset_ends_every_session_and_the_old_password(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "alice")
    alice = session_of(client, "alice")
    root = session_of(client, "root")

    response = act(client, root, settings, "reset-password", "alice")

    assert response.status_code == HTTPStatus.OK
    temporary_password = response.json()["temporary_password"]
    assert me_with(client, alice).status_code == HTTPStatus.UNAUTHORIZED
    client.cookies.clear()
    assert sign_in(client, username="alice").status_code == HTTPStatus.UNAUTHORIZED
    assert (
        sign_in(client, username="alice", password=temporary_password).status_code
        == HTTPStatus.NO_CONTENT
    )


# C4: the last active administrator stays


def test_the_last_active_administrator_cannot_be_suspended_or_demoted(
    settings: Settings, client: TestClient
) -> None:
    # While they are the last, only they could try; "by anyone" is the race
    # below, and the case with a second administrator. A suspended
    # administrator does not count: they cannot administer.
    add_user(settings, "dormant", UserStatus.SUSPENDED, UserRole.ADMIN)
    root = session_of(client, "root")

    suspended = act(client, root, settings, "suspend", "root")
    demoted = set_role(client, root, settings, "root", "user")

    for response in (suspended, demoted):
        assert response.status_code == HTTPStatus.CONFLICT
        assert response.json()["code"] == "last_administrator"
    assert (role_of(settings, "root"), status_of(settings, "root")) == ("admin", "active")
    assert me_with(client, root).status_code == HTTPStatus.OK


def test_with_another_active_administrator_one_can_be_demoted_or_suspended(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "second", role=UserRole.ADMIN)
    root = session_of(client, "root")
    second = session_of(client, "second")

    assert set_role(client, root, settings, "root", "user").status_code == HTTPStatus.OK
    # root is no longer an administrator, so second is now the last one.
    assert act(client, second, settings, "suspend", "root").status_code == HTTPStatus.OK
    assert set_role(client, second, settings, "second", "user").status_code == (HTTPStatus.CONFLICT)
    assert run_sql(settings, "SELECT username, role, status FROM users ORDER BY username") == [
        ("root", "user", "suspended"),
        ("second", "admin", "active"),
    ]


def test_two_administrators_suspending_each_other_at_once_leave_one_active(
    settings: Settings,
) -> None:
    create_administrator(settings)
    add_user(settings, "second", role=UserRole.ADMIN)
    root_id, second_id = (uuid.UUID(account_id(settings, name)) for name in ("root", "second"))

    async def suspend(engine: AsyncEngine, actor_id: uuid.UUID, target_id: uuid.UUID) -> str:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            async with session.begin():
                actor = await session.get_one(User, actor_id)
            try:
                await administration.change_status(session, actor, target_id, StatusChange.SUSPEND)
            # The second to take the lock is either the last administrator, or
            # has just been suspended and may no longer act.
            except administration.LastAdministrator, administration.NotPermitted:
                return "refused"
            return "suspended"

    async def both_at_once() -> list[str]:
        engine = create_database_engine(settings)
        try:
            return list(
                await asyncio.gather(
                    suspend(engine, root_id, second_id), suspend(engine, second_id, root_id)
                )
            )
        finally:
            await engine.dispose()

    outcomes = asyncio.run(both_at_once())

    assert sorted(outcomes) == ["refused", "suspended"]
    assert run_sql(
        settings, "SELECT count(*) FROM users WHERE role = 'admin' AND status = 'active'"
    ) == [(1,)]


def test_a_role_change_takes_effect_on_the_next_request(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "alice")
    alice = session_of(client, "alice")
    root = session_of(client, "root")

    assert set_role(client, root, settings, "alice", "admin").status_code == HTTPStatus.OK
    assert client.get("/admin/accounts", headers=holding(alice)).status_code == HTTPStatus.OK
    assert set_role(client, root, settings, "alice", "user").status_code == HTTPStatus.OK
    assert client.get("/admin/accounts", headers=holding(alice)).status_code == HTTPStatus.FORBIDDEN


def test_an_administrator_cannot_reset_their_own_password(
    settings: Settings, client: TestClient
) -> None:
    """Their own session would end with the temporary password unread: they change it instead."""
    root = session_of(client, "root")

    response = act(client, root, settings, "reset-password", "root")

    assert response.status_code == HTTPStatus.CONFLICT
    assert me_with(client, root).status_code == HTTPStatus.OK
    client.cookies.clear()
    assert sign_in(client).status_code == HTTPStatus.NO_CONTENT


def test_an_administrator_removed_while_acting_is_refused_under_the_lock(
    settings: Settings,
) -> None:
    """Rights read before another administrator's change do not survive it."""
    create_administrator(settings)
    add_user(settings, "second", role=UserRole.ADMIN)
    add_user(settings, "alice")
    root_id, second_id, alice_id = (
        uuid.UUID(account_id(settings, name)) for name in ("root", "second", "alice")
    )

    async def demote_then_act() -> None:
        engine = create_database_engine(settings)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as stale:
                async with stale.begin():
                    second = await stale.get_one(User, second_id)
                async with AsyncSession(engine, expire_on_commit=False) as other:
                    async with other.begin():
                        root = await other.get_one(User, root_id)
                    await administration.change_role(other, root, second_id, UserRole.USER)
                with pytest.raises(administration.NotPermitted):
                    await administration.change_role(stale, second, alice_id, UserRole.ADMIN)
        finally:
            await engine.dispose()

    asyncio.run(demote_then_act())

    assert role_of(settings, "alice") == "user"


# C5: a password chosen by an administrator must be changed first


def test_a_created_account_must_change_its_password_before_anything_else(
    settings: Settings, client: TestClient
) -> None:
    root = session_of(client, "root")
    created = create_account(client, root, "carol", role="admin")
    assert created.status_code == HTTPStatus.CREATED, created.text
    temporary_password = created.json()["temporary_password"]
    elsewhere = session_of(client, "carol", temporary_password)
    carol = session_of(client, "carol", temporary_password)

    refused = client.get("/admin/accounts", headers=holding(carol))
    assert refused.status_code == HTTPStatus.FORBIDDEN
    assert refused.json()["code"] == "password_change_required"
    me = client.get("/me", headers=holding(carol))
    assert me.status_code == HTTPStatus.OK
    assert me.json()["must_change_password"] is True

    changed = client.post(
        "/auth/password",
        json={"current_password": temporary_password, "new_password": NEW_PASSWORD},
        headers=holding(carol),
    )

    assert changed.status_code == HTTPStatus.NO_CONTENT
    assert client.get("/admin/accounts", headers=holding(carol)).status_code == HTTPStatus.OK
    assert client.get("/me", headers=holding(carol)).json()["must_change_password"] is False
    assert me_with(client, elsewhere).status_code == HTTPStatus.UNAUTHORIZED
    assert session_of(client, "carol", NEW_PASSWORD)


@pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.USER])
def test_a_reset_password_must_be_changed_too(
    settings: Settings, client: TestClient, role: UserRole
) -> None:
    # A regular user gets password_change_required too, not not_permitted:
    # the forced change is checked before the role.
    add_user(settings, "alice", role=role)
    root = session_of(client, "root")
    temporary_password = act(client, root, settings, "reset-password", "alice").json()[
        "temporary_password"
    ]
    alice = session_of(client, "alice", temporary_password)

    administration = client.get("/admin/accounts", headers=holding(alice))
    own_data = client.get("/subscriptions", headers=holding(alice))

    for response in (administration, own_data):
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.json()["code"] == "password_change_required"
    assert client.post("/auth/logout", headers=holding(alice)).status_code == (
        HTTPStatus.NO_CONTENT
    )


def test_a_password_change_needs_the_current_password_and_a_different_new_one(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "alice")
    alice = session_of(client, "alice")

    wrong = client.post(
        "/auth/password",
        json={"current_password": "not my password", "new_password": NEW_PASSWORD},
        headers=holding(alice),
    )
    same = client.post(
        "/auth/password",
        json={"current_password": PASSWORD, "new_password": PASSWORD},
        headers=holding(alice),
    )
    short = client.post(
        "/auth/password",
        json={"current_password": PASSWORD, "new_password": "too-short"},
        headers=holding(alice),
    )

    assert wrong.status_code == HTTPStatus.FORBIDDEN
    assert wrong.json()["code"] == "wrong_password"
    for response in (same, short):
        assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT
        assert response.json()["errors"][0]["field"] == "body.new_password"
    client.cookies.clear()
    assert sign_in(client, username="alice").status_code == HTTPStatus.NO_CONTENT


def test_a_password_change_checked_before_a_reset_does_not_overwrite_it(
    settings: Settings, client: TestClient
) -> None:
    """Whoever held the session the reset ended cannot keep the account."""
    add_user(settings, "alice")
    alice_id = uuid.UUID(account_id(settings, "alice"))
    root = session_of(client, "root")

    async def change_with_what_was_read_before_the_reset() -> None:
        engine = create_database_engine(settings)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                async with session.begin():
                    alice = await session.get_one(User, alice_id)
                # The reset lands while the change is being checked.
                assert act(client, root, settings, "reset-password", "alice").is_success
                with pytest.raises(service.PasswordChangedMeanwhile):
                    await service.change_password(
                        session, PasswordHasher(settings), alice, None, PASSWORD, NEW_PASSWORD
                    )
        finally:
            await engine.dispose()

    asyncio.run(change_with_what_was_read_before_the_reset())

    assert run_sql(settings, "SELECT must_change_password FROM users WHERE username = 'alice'") == [
        (True,)
    ]


@pytest.fixture
def strictly_limited_client(migrated_database_url: str) -> Iterator[TestClient]:
    settings = account_settings(migrated_database_url, login_failure_limit=2)
    add_user(settings, "alice")
    yield from app_client(settings)


def test_guessing_the_current_password_is_limited_like_signing_in(
    strictly_limited_client: TestClient,
) -> None:
    client = strictly_limited_client
    alice = session_of(client, "alice")

    answers = [
        client.post(
            "/auth/password",
            json={"current_password": "a wrong guess", "new_password": NEW_PASSWORD},
            headers=holding(alice),
        ).status_code
        for _ in range(3)
    ]

    assert answers == [HTTPStatus.FORBIDDEN, HTTPStatus.FORBIDDEN, HTTPStatus.TOO_MANY_REQUESTS]


# C6: asking for an account


def register(client: TestClient, username: str, email: str | None = None) -> httpx2.Response:
    return client.post(
        "/auth/register",
        json={
            "username": username,
            "email": email or f"{username}@example.org",
            "password": PASSWORD,
        },
    )


def test_registration_is_closed_by_default(settings: Settings, client: TestClient) -> None:
    client.cookies.clear()

    assert client.get("/auth/registration").json() == {"open": False}
    response = register(client, "dave")

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert run_sql(settings, "SELECT count(*) FROM users WHERE username = 'dave'") == [(0,)]


@pytest.fixture
def open_client(migrated_database_url: str) -> Iterator[TestClient]:
    settings = account_settings(migrated_database_url, self_registration=True, registration_limit=4)
    create_administrator(settings)
    add_user(settings, "alice")
    yield from app_client(settings)


def test_an_open_registration_creates_an_account_that_waits_for_approval(
    migrated_database_url: str, open_client: TestClient
) -> None:
    settings = account_settings(migrated_database_url)

    assert open_client.get("/auth/registration").json() == {"open": True}
    assert register(open_client, "Dave").status_code == HTTPStatus.NO_CONTENT

    assert run_sql(
        settings, "SELECT role, status, must_change_password FROM users WHERE username = 'dave'"
    ) == [("user", "pending", False)]
    refused = sign_in(open_client, username="dave")
    assert refused.status_code == HTTPStatus.FORBIDDEN
    assert refused.json()["code"] == "account_not_active"
    assert "waiting for an administrator's approval" in refused.json()["detail"]

    root = session_of(open_client, "root")
    act(open_client, root, settings, "approve", "dave")
    assert session_of(open_client, "dave")


@pytest.mark.parametrize(
    ("username", "email"),
    [("ALICE", "someone@example.org"), ("someone", "Alice@Example.org")],
)
def test_a_taken_name_or_email_is_answered_like_a_new_one_and_creates_nothing(
    migrated_database_url: str, open_client: TestClient, username: str, email: str
) -> None:
    """Spec section 17.2: registration must not reveal who has an account here."""
    fresh = register(open_client, "fresh", "fresh@example.org")
    taken = register(open_client, username, email)

    assert (taken.status_code, taken.content) == (fresh.status_code, fresh.content)
    settings = account_settings(migrated_database_url)
    assert run_sql(
        settings,
        "SELECT username, status FROM users WHERE username IN ('alice', 'someone') "
        "OR lower(email) = 'alice@example.org'",
    ) == [("alice", "active")]


def test_malformed_details_are_refused_field_by_field(open_client: TestClient) -> None:
    response = register(open_client, "x", "not-an-address")

    assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT
    assert response.json()["errors"][0]["field"] == "body.username"


def test_registrations_beyond_the_limit_are_refused_for_a_while(
    migrated_database_url: str, open_client: TestClient
) -> None:
    for number in range(4):
        register(open_client, f"person{number}")

    response = register(open_client, "one-too-many")

    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert int(response.headers["retry-after"]) > 0
    settings = account_settings(migrated_database_url)
    assert run_sql(settings, "SELECT count(*) FROM users WHERE username = 'one-too-many'") == [(0,)]


def test_a_request_for_an_account_cannot_choose_its_role_or_status(
    migrated_database_url: str, open_client: TestClient
) -> None:
    open_client.post(
        "/auth/register",
        json={
            "username": "mallory",
            "email": "mallory@example.org",
            "password": PASSWORD,
            "role": "admin",
            "status": "active",
        },
    )

    settings = account_settings(migrated_database_url)
    assert run_sql(settings, "SELECT role, status FROM users WHERE username = 'mallory'") == [
        ("user", "pending")
    ]


# Creating accounts, and the list


def test_a_created_account_is_active_and_its_details_are_checked(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "alice")
    root = session_of(client, "root")

    created = create_account(client, root, "Carol")
    taken = create_account(client, root, "ALICE")
    malformed = client.post(
        "/admin/accounts",
        json={"username": "carol2", "email": "not-an-address"},
        headers=holding(root),
    )

    assert created.status_code == HTTPStatus.CREATED
    assert created.json()["account"]["username"] == "carol"
    assert run_sql(
        settings, "SELECT role, status, must_change_password FROM users WHERE username = 'carol'"
    ) == [("user", "active", True)]
    assert taken.status_code == HTTPStatus.CONFLICT
    assert taken.json()["code"] == "account_taken"
    assert malformed.status_code == HTTPStatus.UNPROCESSABLE_CONTENT
    assert malformed.json()["errors"][0]["field"] == "body.email"


def test_waiting_accounts_come_first_and_are_counted_for_administrators_only(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "alice")
    add_user(settings, "zed", UserStatus.PENDING)
    add_user(settings, "bob", UserStatus.PENDING)
    add_user(settings, "eve", UserStatus.SUSPENDED)
    root = session_of(client, "root")
    alice = session_of(client, "alice")

    listed = client.get("/admin/accounts", headers=holding(root)).json()["accounts"]

    # Waiting accounts in the order they asked, then everyone else by name.
    assert [account["username"] for account in listed] == ["zed", "bob", "alice", "eve", "root"]
    assert set(listed[0]) == {
        "id",
        "username",
        "email",
        "role",
        "status",
        "must_change_password",
        "created_at",
        "last_login_at",
    }
    assert client.get("/me", headers=holding(root)).json()["waiting_accounts"] == 2
    assert client.get("/me", headers=holding(alice)).json()["waiting_accounts"] is None


# C7: every administrative action is audited, without secrets


def test_every_administrative_action_writes_one_audit_event(
    settings: Settings, client: TestClient
) -> None:
    add_user(settings, "alice", UserStatus.PENDING)
    add_user(settings, "bob", UserStatus.PENDING)
    root = session_of(client, "root")

    create_account(client, root, "carol")
    act(client, root, settings, "approve", "alice")
    act(client, root, settings, "reject", "bob")
    act(client, root, settings, "suspend", "alice")
    act(client, root, settings, "reactivate", "alice")
    set_role(client, root, settings, "alice", "admin")
    act(client, root, settings, "reset-password", "alice")

    events = run_sql(
        settings,
        "SELECT actor.username, action, target.username, details::text "
        "FROM audit_events "
        "JOIN users actor ON actor.id = actor_user_id "
        "JOIN users target ON target.id = target_id "
        "ORDER BY audit_events.created_at",
    )
    assert [event[:3] for event in events] == [
        ("root", "account_created", "carol"),
        ("root", "account_approved", "alice"),
        ("root", "account_rejected", "bob"),
        ("root", "account_suspended", "alice"),
        ("root", "account_reactivated", "alice"),
        ("root", "role_changed", "alice"),
        ("root", "password_reset", "alice"),
    ]
    assert events[5][3] == '{"role": "admin"}'


def test_a_password_change_is_audited_as_its_owner(settings: Settings, client: TestClient) -> None:
    add_user(settings, "alice")
    alice = session_of(client, "alice")

    client.post(
        "/auth/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        headers=holding(alice),
    )

    assert run_sql(
        settings,
        "SELECT actor.username, action FROM audit_events "
        "JOIN users actor ON actor.id = actor_user_id",
    ) == [("alice", "password_changed")]


# C8: temporary passwords are random, long and shown once


def test_a_temporary_password_is_random_long_and_never_kept_or_shown_again(
    settings: Settings, client: TestClient, captured_logs: CapturedLogs
) -> None:
    add_user(settings, "alice")
    root = session_of(client, "root")

    created = create_account(client, root, "carol")
    reset = act(client, root, settings, "reset-password", "alice")
    temporary_passwords = [
        created.json()["temporary_password"],
        reset.json()["temporary_password"],
    ]
    listed = client.get("/admin/accounts", headers=holding(root))

    assert temporary_passwords[0] != temporary_passwords[1]
    for response in (created, reset):
        assert response.headers["cache-control"] == "no-store"
    stored = str(run_sql(settings, "SELECT * FROM users")) + str(
        run_sql(settings, "SELECT * FROM audit_events")
    )
    for temporary_password in temporary_passwords:
        assert len(temporary_password) >= 16
        assert temporary_password not in stored
        assert temporary_password not in listed.text
        assert temporary_password not in captured_logs.text()
    assert "$argon2" not in listed.text + captured_logs.text()
    assert "$argon2" not in str(run_sql(settings, "SELECT details::text FROM audit_events"))
