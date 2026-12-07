"""Request and response bodies of the account routes."""

import uuid

from pydantic import BaseModel, Field

from n2watch.accounts.service import MAX_PASSWORD_LENGTH
from n2watch.accounts.tables import UserRole


class SignInRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


class Me(BaseModel):
    id: uuid.UUID
    username: str
    email: str
    role: UserRole
