"""Account administration: approval, creation, suspension, roles and password resets (FR-01, §17.2).

Each function takes the administrator acting and refuses anyone else
(`NotPermitted`), whatever calls it; the routes also take `AdminUser`. Each
change records itself as an audit event in the same transaction. Every change
locks the users table first and then checks the administrator again: two
administrators acting at once must not, between them, leave no active
administrator, nor may one act after another has removed their rights. Changes
are rare enough that taking them one at a time costs nothing.
"""

import secrets
import uuid
from enum import StrEnum
from typing import NamedTuple

from sqlalchemy import case, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.accounts.audit import record_audit_event
from nt2w.accounts.passwords import PasswordHasher
from nt2w.accounts.service import (
    add_account,
    check_account_details,
    normalise_username,
    revoke_sessions,
)
from nt2w.accounts.tables import AuditAction, User, UserRole, UserStatus

# Lower-case letters and digits without look-alikes (no i, l, o, 0 or 1), easy
# to read out and to type on a phone: 20 of them hold about 99 bits.
TEMPORARY_PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # not a secret: gitleaks:allow
TEMPORARY_PASSWORD_LENGTH = 20


class NotPermitted(Exception):
    """The person acting is not, or is no longer, an active administrator."""


class AccountNotFound(Exception):
    pass


class InvalidState(Exception):
    """The account's status does not allow this change."""


class LastAdministrator(Exception):
    """The change would leave no active administrator."""


class OwnPassword(Exception):
    """An administrator may not reset their own password; they change it instead.

    The reset would end their own session, and the temporary password would be
    lost with it.
    """


class StatusChange(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"
    SUSPEND = "suspend"
    REACTIVATE = "reactivate"


class _Move(NamedTuple):
    allowed_from: frozenset[UserStatus]
    to: UserStatus
    recorded_as: AuditAction


# The only moves between states (spec section 17.2). A rejection can be undone by
# approving the account after all; nothing else leads back to pending.
_MOVES = {
    StatusChange.APPROVE: _Move(
        frozenset({UserStatus.PENDING, UserStatus.REJECTED}),
        UserStatus.ACTIVE,
        AuditAction.ACCOUNT_APPROVED,
    ),
    StatusChange.REJECT: _Move(
        frozenset({UserStatus.PENDING}), UserStatus.REJECTED, AuditAction.ACCOUNT_REJECTED
    ),
    StatusChange.SUSPEND: _Move(
        frozenset({UserStatus.ACTIVE}), UserStatus.SUSPENDED, AuditAction.ACCOUNT_SUSPENDED
    ),
    StatusChange.REACTIVATE: _Move(
        frozenset({UserStatus.SUSPENDED}), UserStatus.ACTIVE, AuditAction.ACCOUNT_REACTIVATED
    ),
}


async def list_accounts(session: AsyncSession, administrator: User) -> list[User]:
    """Every account: those waiting for approval first, oldest first; then the rest by name."""
    require_administrator(administrator)
    is_waiting = case((User.status == UserStatus.PENDING, 0), else_=1)
    waiting_since = case((User.status == UserStatus.PENDING, User.created_at))
    async with session.begin():
        accounts = await session.scalars(
            select(User).order_by(is_waiting, waiting_since, User.username)
        )
        return list(accounts)


async def count_waiting_accounts(session: AsyncSession, administrator: User) -> int:
    require_administrator(administrator)
    async with session.begin():
        waiting = await session.scalar(
            select(func.count()).select_from(User).where(User.status == UserStatus.PENDING)
        )
    return waiting or 0


async def create_account(
    session: AsyncSession,
    passwords: PasswordHasher,
    administrator: User,
    username: str,
    email: str,
    role: UserRole,
) -> tuple[User, str]:
    """Create an active account and return it with its temporary password.

    The password is returned only here, and its owner must change it at their
    first sign-in.

    Raises:
        AccountDetailsInvalid: the username or email is malformed.
        AccountTaken: another account has the username or email.
    """
    username = normalise_username(username)
    temporary_password = _temporary_password()
    check_account_details(username, email, temporary_password)
    password_hash = await passwords.hash(temporary_password)
    async with session.begin():
        await _lock_accounts_as(session, administrator)
        account = User(
            username=username,
            email=email,
            password_hash=password_hash,
            role=role,
            status=UserStatus.ACTIVE,
            must_change_password=True,
        )
        await add_account(session, account)
        record_audit_event(
            session, administrator, AuditAction.ACCOUNT_CREATED, account.id, {"role": role}
        )
    return account, temporary_password


async def change_status(
    session: AsyncSession, administrator: User, account_id: uuid.UUID, change: StatusChange
) -> User:
    """Approve, reject, suspend or reactivate an account. Suspension ends its sessions.

    Raises:
        AccountNotFound, InvalidState, LastAdministrator.
    """
    move = _MOVES[change]
    async with session.begin():
        await _lock_accounts_as(session, administrator)
        account = await _account(session, account_id)
        if account.status not in move.allowed_from:
            raise InvalidState
        if change == StatusChange.SUSPEND and await _is_last_active_administrator(session, account):
            raise LastAdministrator
        previous_status = account.status
        account.status = move.to
        if move.to != UserStatus.ACTIVE:
            # Sessions are revoked, not just refused while inactive, so that
            # reactivation does not revive them.
            await revoke_sessions(session, account.id)
        record_audit_event(
            session, administrator, move.recorded_as, account.id, {"from": previous_status}
        )
    return account


async def change_role(
    session: AsyncSession, administrator: User, account_id: uuid.UUID, role: UserRole
) -> User:
    """Make an account an administrator or a regular user; the next request sees the change.

    Asking for the role the account already has changes nothing and records nothing.

    Raises:
        AccountNotFound, LastAdministrator.
    """
    async with session.begin():
        await _lock_accounts_as(session, administrator)
        account = await _account(session, account_id)
        if account.role == role:
            return account
        if role == UserRole.USER and await _is_last_active_administrator(session, account):
            raise LastAdministrator
        account.role = role
        record_audit_event(
            session, administrator, AuditAction.ROLE_CHANGED, account.id, {"role": role}
        )
    return account


async def reset_password(
    session: AsyncSession, passwords: PasswordHasher, administrator: User, account_id: uuid.UUID
) -> str:
    """Give the account a temporary password, end its sessions, and return the password once.

    Its owner must change it at their next sign-in.

    Raises:
        AccountNotFound, OwnPassword.
    """
    if account_id == administrator.id:
        raise OwnPassword
    temporary_password = _temporary_password()
    password_hash = await passwords.hash(temporary_password)
    async with session.begin():
        await _lock_accounts_as(session, administrator)
        account = await _account(session, account_id)
        account.password_hash = password_hash
        account.must_change_password = True
        await revoke_sessions(session, account.id)
        record_audit_event(session, administrator, AuditAction.PASSWORD_RESET, account.id)
    return temporary_password


async def _lock_accounts_as(session: AsyncSession, administrator: User) -> None:
    """Take the users table for this change, then check the administrator again.

    Their rights were read before the lock; another administrator may have
    suspended or demoted them since.
    """
    # Conflicts with itself, so administrative changes run one at a time.
    # Reading accounts goes on; a sign-in's update waits the few milliseconds.
    await session.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
    await session.refresh(administrator)
    require_administrator(administrator)


def require_administrator(user: User) -> None:
    """Raise `NotPermitted` unless the user, as last read, is an active administrator."""
    if user.role != UserRole.ADMIN or user.status != UserStatus.ACTIVE:
        raise NotPermitted


def _temporary_password() -> str:
    return "".join(
        secrets.choice(TEMPORARY_PASSWORD_ALPHABET) for _ in range(TEMPORARY_PASSWORD_LENGTH)
    )


async def _account(session: AsyncSession, account_id: uuid.UUID) -> User:
    # populate_existing: the administrator's own row may already be in this
    # session, as it was read before the lock was taken.
    account = await session.get(User, account_id, populate_existing=True)
    if account is None:
        raise AccountNotFound
    return account


async def _is_last_active_administrator(session: AsyncSession, account: User) -> bool:
    if account.role != UserRole.ADMIN or account.status != UserStatus.ACTIVE:
        return False
    others = await session.scalar(
        select(func.count())
        .select_from(User)
        .where(
            User.role == UserRole.ADMIN,
            User.status == UserStatus.ACTIVE,
            User.id != account.id,
        )
    )
    return others == 0
