"""The session cookie, and `CurrentUser`, which every route that needs a signed-in user takes.

@router.get("/channels")
async def list_channels(user: CurrentUser, ...) -> ...

`AdminUser` is for routes only administrators may use.
"""

from http import HTTPStatus
from typing import Annotated

from fastapi import Cookie, Depends, Response

from n2watch.accounts import service
from n2watch.accounts.tables import User, UserRole
from n2watch.core.dependencies import DatabaseSession
from n2watch.core.problems import ProblemCode, ProblemError
from n2watch.core.settings import Settings

SESSION_COOKIE = "n2watch_session"

SessionToken = Annotated[str | None, Cookie(alias=SESSION_COOKIE)]


async def signed_in_user(session: DatabaseSession, token: SessionToken = None) -> User:
    """The signed-in, active user, or a 401 problem."""
    user = await service.user_for_session(session, token) if token else None
    if user is None:
        raise ProblemError(
            HTTPStatus.UNAUTHORIZED, ProblemCode.NOT_AUTHENTICATED, "Sign in to continue."
        )
    return user


# Only /me, the password change and sign-out take this: they are all a person
# whose password was chosen by an administrator may use until they change it.
SignedInUser = Annotated[User, Depends(signed_in_user)]


async def current_user(user: SignedInUser) -> User:
    """The signed-in user, or a 403 problem while they must change their password (FR-01)."""
    if user.must_change_password:
        raise ProblemError(
            HTTPStatus.FORBIDDEN,
            ProblemCode.PASSWORD_CHANGE_REQUIRED,
            "Choose a new password to continue.",
        )
    return user


CurrentUser = Annotated[User, Depends(current_user)]


async def administrator(user: CurrentUser) -> User:
    """The signed-in user if they are an administrator, or a 403 problem."""
    if user.role != UserRole.ADMIN:
        raise ProblemError(
            HTTPStatus.FORBIDDEN, ProblemCode.NOT_PERMITTED, "Only an administrator may do this."
        )
    return user


AdminUser = Annotated[User, Depends(administrator)]


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    # HttpOnly: page scripts cannot read it. SameSite=Lax: other sites' forms
    # and scripts cannot send it (core/cross_site.py also checks).
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_lifetime_days * 24 * 60 * 60,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )
