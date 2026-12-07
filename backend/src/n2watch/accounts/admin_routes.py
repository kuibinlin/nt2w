"""Account administration, for administrators only (spec sections 11 and 17.2).

Anyone else gets 403 `not_permitted` from every route here: the router takes
`AdminUser` for all of them, so a route added later cannot forget it.
"""

import uuid
from http import HTTPStatus

from fastapi import APIRouter, Depends, Response

from n2watch.accounts import administration, service
from n2watch.accounts.administration import StatusChange
from n2watch.accounts.dependencies import Passwords
from n2watch.accounts.routes import account_taken_problem, invalid_details_problem
from n2watch.accounts.schemas import (
    Account,
    AccountList,
    CreatedAccount,
    NewAccount,
    RoleChange,
    TemporaryPassword,
)
from n2watch.accounts.sessions import AdminUser, administrator
from n2watch.accounts.tables import User
from n2watch.core.dependencies import DatabaseSession
from n2watch.core.problems import ProblemCode, ProblemError

router = APIRouter(prefix="/admin", tags=["administration"], dependencies=[Depends(administrator)])


@router.get("/accounts")
async def list_accounts(session: DatabaseSession) -> AccountList:
    accounts = await administration.list_accounts(session)
    return AccountList(accounts=[_account(account) for account in accounts])


@router.post("/accounts", status_code=HTTPStatus.CREATED)
async def create_account(
    new_account: NewAccount,
    response: Response,
    user: AdminUser,
    session: DatabaseSession,
    passwords: Passwords,
) -> CreatedAccount:
    """Create an active account; its temporary password is in this response and nowhere else."""
    try:
        account, temporary_password = await administration.create_account(
            session, passwords, user, new_account.username, new_account.email, new_account.role
        )
    except service.AccountDetailsInvalid as error:
        raise invalid_details_problem(error) from None
    except service.AccountTaken as error:
        raise account_taken_problem(error) from None
    _not_to_be_kept(response)
    return CreatedAccount(account=_account(account), temporary_password=temporary_password)


@router.post("/accounts/{account_id}/approve")
async def approve(account_id: uuid.UUID, user: AdminUser, session: DatabaseSession) -> Account:
    return await _change_status(session, user, account_id, StatusChange.APPROVE)


@router.post("/accounts/{account_id}/reject")
async def reject(account_id: uuid.UUID, user: AdminUser, session: DatabaseSession) -> Account:
    return await _change_status(session, user, account_id, StatusChange.REJECT)


@router.post("/accounts/{account_id}/suspend")
async def suspend(account_id: uuid.UUID, user: AdminUser, session: DatabaseSession) -> Account:
    """Suspend an active account and end its sessions."""
    return await _change_status(session, user, account_id, StatusChange.SUSPEND)


@router.post("/accounts/{account_id}/reactivate")
async def reactivate(account_id: uuid.UUID, user: AdminUser, session: DatabaseSession) -> Account:
    return await _change_status(session, user, account_id, StatusChange.REACTIVATE)


@router.put("/accounts/{account_id}/role")
async def change_role(
    account_id: uuid.UUID, change: RoleChange, user: AdminUser, session: DatabaseSession
) -> Account:
    try:
        account = await administration.change_role(session, user, account_id, change.role)
    except administration.AccountNotFound:
        raise _not_found() from None
    except administration.LastAdministrator:
        raise _last_administrator() from None
    return _account(account)


@router.post("/accounts/{account_id}/reset-password")
async def reset_password(
    account_id: uuid.UUID,
    response: Response,
    user: AdminUser,
    session: DatabaseSession,
    passwords: Passwords,
) -> TemporaryPassword:
    """End the account's sessions and give it a temporary password, in this response only."""
    try:
        temporary_password = await administration.reset_password(
            session, passwords, user, account_id
        )
    except administration.AccountNotFound:
        raise _not_found() from None
    _not_to_be_kept(response)
    return TemporaryPassword(temporary_password=temporary_password)


async def _change_status(
    session: DatabaseSession, user: User, account_id: uuid.UUID, change: StatusChange
) -> Account:
    try:
        account = await administration.change_status(session, user, account_id, change)
    except administration.AccountNotFound:
        raise _not_found() from None
    except administration.InvalidState:
        raise ProblemError(
            HTTPStatus.CONFLICT,
            ProblemCode.INVALID_STATE,
            "The account's state does not allow this. Reload to see its state now.",
        ) from None
    except administration.LastAdministrator:
        raise _last_administrator() from None
    return _account(account)


def _account(account: User) -> Account:
    return Account.model_validate(account, from_attributes=True)


def _not_to_be_kept(response: Response) -> None:
    # The body holds a password: no browser or proxy cache may keep a copy.
    response.headers["Cache-Control"] = "no-store"


def _not_found() -> ProblemError:
    return ProblemError(HTTPStatus.NOT_FOUND, ProblemCode.NOT_FOUND, "There is no such account.")


def _last_administrator() -> ProblemError:
    return ProblemError(
        HTTPStatus.CONFLICT,
        ProblemCode.LAST_ADMINISTRATOR,
        "This is the last active administrator. Make another account an administrator first.",
    )
