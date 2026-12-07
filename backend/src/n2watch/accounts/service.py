"""Accounts and sessions: the rules, with no HTTP in them (FR-01, spec section 17.2).

Each function owns its transactions. Password hashing happens outside any
transaction, since it deliberately takes tens of milliseconds.
"""

import hashlib
import re
import secrets
import uuid
from datetime import timedelta

from psycopg.errors import UniqueViolation
from sqlalchemy import exists, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.accounts.audit import record_audit_event
from n2watch.accounts.passwords import PasswordHasher
from n2watch.accounts.tables import AuditAction, User, UserRole, UserSession, UserStatus

USERNAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9._-]{2,31}")
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MAX_EMAIL_LENGTH = 254
MIN_PASSWORD_LENGTH = 12
# Long enough for any passphrase, short enough that hashing one is not a burden.
MAX_PASSWORD_LENGTH = 1024


class AccountDetailsInvalid(Exception):
    def __init__(self, field: str, problem: str) -> None:
        super().__init__(f"{field}: {problem}")
        self.field = field
        self.problem = problem


class AccountTaken(Exception):
    """Another account already has this username or email, ignoring case."""

    def __init__(self, field: str) -> None:
        super().__init__(field)
        self.field = field


class AdministratorExists(Exception):
    """The first administrator was created already; later ones come from administration."""


class InvalidCredentials(Exception):
    """No such username, or the wrong password: deliberately not told apart."""


class AccountNotActive(Exception):
    """The password is right, but the account is pending, rejected or suspended."""

    def __init__(self, status: UserStatus) -> None:
        super().__init__(status)
        self.status = status


class WrongPassword(Exception):
    """The current password given to change it is not the account's password."""


class PasswordChangedMeanwhile(Exception):
    """The password was replaced (by an administrator's reset) while a change was being checked."""


def normalise_username(username: str) -> str:
    return username.lower()


async def create_first_administrator(
    session: AsyncSession, passwords: PasswordHasher, username: str, email: str, password: str
) -> User:
    """Create the one administrator an installation starts with; refuse if there is one."""
    username = normalise_username(username)
    check_account_details(username, email, password)
    password_hash = await passwords.hash(password)

    async with session.begin():
        # Two runs at once must not both find no administrator.
        await session.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
        if await session.scalar(select(exists().where(User.role == UserRole.ADMIN))):
            raise AdministratorExists
        user = User(
            username=username,
            email=email,
            password_hash=password_hash,
            role=UserRole.ADMIN,
            status=UserStatus.ACTIVE,
        )
        await add_account(session, user)
    return user


async def register(
    session: AsyncSession, passwords: PasswordHasher, username: str, email: str, password: str
) -> None:
    """Create an account that may not sign in until an administrator approves it (FR-01).

    A username or email another account has is not refused: nothing is created,
    and the caller cannot tell, so that registration does not reveal who has an
    account here (spec section 17.2). The password is hashed either way, so
    that the time taken does not tell either.
    """
    username = normalise_username(username)
    check_account_details(username, email, password)
    password_hash = await passwords.hash(password)
    try:
        async with session.begin():
            await add_account(
                session,
                User(
                    username=username,
                    email=email,
                    password_hash=password_hash,
                    role=UserRole.USER,
                    status=UserStatus.PENDING,
                ),
            )
    except AccountTaken:
        return


async def sign_in(
    session: AsyncSession,
    passwords: PasswordHasher,
    username: str,
    password: str,
    lifetime: timedelta,
    previous_token: str | None,
) -> str:
    """Start a session for an active account and return its token.

    The session the browser held before, if any, is revoked, so that a token
    seen before signing in is worthless afterwards.

    Raises:
        InvalidCredentials: no such username, or the wrong password.
        AccountNotActive: the right password for an account that may not sign in.
    """
    async with session.begin():
        user = await session.scalar(
            select(User).where(User.username == normalise_username(username))
        )
    password_matches, updated_hash = await passwords.verify(
        password, user.password_hash if user else None
    )
    if user is None or not password_matches:
        raise InvalidCredentials
    if user.status != UserStatus.ACTIVE:
        raise AccountNotActive(user.status)

    token = secrets.token_urlsafe(32)
    async with session.begin():
        if previous_token is not None:
            await _revoke(session, previous_token)
        session.add(
            UserSession(
                user_id=user.id,
                token_hash=_token_hash(token),
                expires_at=func.now() + lifetime,
            )
        )
        user.last_login_at = func.now()
        if updated_hash is not None:
            # The hashing cost has changed since this hash was made: keep every
            # stored hash at the current cost, so that all checks take as long.
            user.password_hash = updated_hash
    return token


async def sign_out(session: AsyncSession, token: str) -> None:
    async with session.begin():
        await _revoke(session, token)


async def change_password(
    session: AsyncSession,
    passwords: PasswordHasher,
    user: User,
    current_token: str | None,
    current_password: str,
    new_password: str,
) -> None:
    """Replace the user's password with one of their own and end their other sessions.

    This also ends the forced change that follows an administrator's choice of
    password. The session holding `current_token` is kept.

    Raises:
        WrongPassword: `current_password` is not the user's password.
        AccountDetailsInvalid: the new password is the current one.
        PasswordChangedMeanwhile: an administrator reset the password while
            this change was being checked; the reset stands.
    """
    matches, _ = await passwords.verify(current_password, user.password_hash)
    if not matches:
        raise WrongPassword
    if new_password == current_password:
        raise AccountDetailsInvalid("new_password", "must differ from the current password")
    password_hash = await passwords.hash(new_password)
    async with session.begin():
        # Only over the hash just checked: a reset that landed in between must
        # not be overwritten by whoever held the session it ended.
        changed = await session.scalar(
            update(User)
            .where(User.id == user.id, User.password_hash == user.password_hash)
            .values(password_hash=password_hash, must_change_password=False)
            .returning(User.id)
        )
        if changed is None:
            raise PasswordChangedMeanwhile
        await revoke_sessions(session, user.id, except_token=current_token)
        record_audit_event(session, user, AuditAction.PASSWORD_CHANGED, user.id)


async def user_for_session(session: AsyncSession, token: str) -> User | None:
    """The active account whose live session holds this token, if there is one."""
    async with session.begin():
        return await session.scalar(
            select(User)
            .join(UserSession, UserSession.user_id == User.id)
            .where(
                UserSession.token_hash == _token_hash(token),
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > func.now(),
                User.status == UserStatus.ACTIVE,
            )
        )


async def add_account(session: AsyncSession, user: User) -> None:
    """Insert a new account inside the caller's transaction.

    Raises:
        AccountTaken: another account has the username or email, ignoring case.
    """
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as error:
        if not isinstance(error.orig, UniqueViolation):
            raise
        raise AccountTaken(_field_of(error.orig)) from None


async def revoke_sessions(
    session: AsyncSession, user_id: uuid.UUID, except_token: str | None = None
) -> None:
    """End every live session of the account, inside the caller's transaction, but one if named."""
    statement = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
    )
    if except_token is not None:
        statement = statement.where(UserSession.token_hash != _token_hash(except_token))
    await session.execute(statement.values(revoked_at=func.now()))


def check_account_details(username: str, email: str, password: str) -> None:
    if not USERNAME_PATTERN.fullmatch(username):
        raise AccountDetailsInvalid(
            "username",
            "must be 3 to 32 letters, digits, dots, dashes or underscores, "
            "starting with a letter or digit",
        )
    if len(email) > MAX_EMAIL_LENGTH or not EMAIL_PATTERN.fullmatch(email):
        raise AccountDetailsInvalid("email", "is not an email address")
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise AccountDetailsInvalid(
            "password", f"must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters"
        )


def _field_of(violation: UniqueViolation) -> str:
    """Which unique column the insert collided with, from the constraint's name."""
    return "email" if "email" in (violation.diag.constraint_name or "") else "username"


def _token_hash(token: str) -> bytes:
    # A plain SHA-256 is enough: the token is 32 random bytes, not a password.
    return hashlib.sha256(token.encode()).digest()


async def _revoke(session: AsyncSession, token: str) -> None:
    await session.execute(
        update(UserSession)
        .where(UserSession.token_hash == _token_hash(token), UserSession.revoked_at.is_(None))
        .values(revoked_at=func.now())
    )
