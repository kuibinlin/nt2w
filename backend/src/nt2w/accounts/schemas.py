"""Request and response bodies of the account routes and the administration routes."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from nt2w.accounts.service import MAX_EMAIL_LENGTH, MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from nt2w.accounts.tables import UserRole, UserStatus

# Generous: a valid username has at most 32 characters, and the service checks
# the pattern.
MAX_USERNAME_LENGTH = 64


class SignInRequest(BaseModel):
    username: str = Field(min_length=1, max_length=MAX_USERNAME_LENGTH)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


class Me(BaseModel):
    id: uuid.UUID
    username: str
    email: str
    role: UserRole
    must_change_password: bool
    """Until it is false, every route but /me, the password change and sign-out answers 403."""
    waiting_accounts: int | None
    """For an administrator, how many accounts wait for approval; null for anyone else."""
    timezone: str
    """The zone the user's dates and times are shown in (IANA name)."""


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


class Registration(BaseModel):
    """Whether people may ask for an account."""

    open: bool


class RegistrationRequest(BaseModel):
    username: str = Field(min_length=1, max_length=MAX_USERNAME_LENGTH)
    email: str = Field(min_length=1, max_length=MAX_EMAIL_LENGTH)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


# Administration


class Account(BaseModel):
    id: uuid.UUID
    username: str
    email: str
    role: UserRole
    status: UserStatus
    must_change_password: bool
    created_at: datetime
    last_login_at: datetime | None


class AccountList(BaseModel):
    """Every account, those waiting for approval first.

    Not paginated: an installation has tens of accounts, and the waiting ones
    must all be seen at once.
    """

    accounts: list[Account]


class NewAccount(BaseModel):
    username: str = Field(min_length=1, max_length=MAX_USERNAME_LENGTH)
    email: str = Field(min_length=1, max_length=MAX_EMAIL_LENGTH)
    role: UserRole = UserRole.USER


class TemporaryPassword(BaseModel):
    temporary_password: str
    """Shown this once; its owner must replace it at their next sign-in."""


class CreatedAccount(TemporaryPassword):
    account: Account


class RoleChange(BaseModel):
    role: UserRole
