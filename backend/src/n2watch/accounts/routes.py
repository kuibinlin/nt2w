"""Signing in and out, and who is signed in (spec section 11)."""

from datetime import timedelta
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from n2watch.accounts import service
from n2watch.accounts.login_failures import LoginFailures
from n2watch.accounts.passwords import PasswordHasher
from n2watch.accounts.schemas import Me, SignInRequest
from n2watch.accounts.sessions import (
    CurrentUser,
    SessionToken,
    clear_session_cookie,
    set_session_cookie,
)
from n2watch.core.dependencies import AppSettings, DatabaseSession
from n2watch.core.problems import ProblemCode, ProblemError

router = APIRouter(tags=["accounts"])


def _password_hasher(request: Request) -> PasswordHasher:
    hasher: PasswordHasher = request.app.state.password_hasher
    return hasher


def _login_failures(request: Request) -> LoginFailures:
    failures: LoginFailures = request.app.state.login_failures
    return failures


@router.post("/auth/login", status_code=HTTPStatus.NO_CONTENT)
async def login(
    credentials: SignInRequest,
    response: Response,
    session: DatabaseSession,
    settings: AppSettings,
    passwords: Annotated[PasswordHasher, Depends(_password_hasher)],
    failures: Annotated[LoginFailures, Depends(_login_failures)],
    previous_token: SessionToken = None,
) -> None:
    username = service.normalise_username(credentials.username)
    retry_after = failures.retry_after_seconds(username)
    if retry_after:
        raise ProblemError(
            HTTPStatus.TOO_MANY_REQUESTS,
            ProblemCode.TOO_MANY_ATTEMPTS,
            "Too many failed attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    try:
        token = await service.sign_in(
            session,
            passwords,
            username,
            credentials.password,
            timedelta(days=settings.session_lifetime_days),
            previous_token,
        )
    except service.InvalidCredentials:
        failures.record(username)
        raise ProblemError(
            HTTPStatus.UNAUTHORIZED,
            ProblemCode.INVALID_CREDENTIALS,
            "The username or password is incorrect.",
        ) from None
    except service.AccountNotActive:
        raise ProblemError(
            HTTPStatus.FORBIDDEN,
            ProblemCode.ACCOUNT_NOT_ACTIVE,
            "This account is not active. An administrator can activate it.",
        ) from None
    failures.clear(username)
    set_session_cookie(response, token, settings)


@router.post("/auth/logout", status_code=HTTPStatus.NO_CONTENT)
async def logout(
    response: Response, session: DatabaseSession, settings: AppSettings, token: SessionToken = None
) -> None:
    if token:
        await service.sign_out(session, token)
    clear_session_cookie(response, settings)


@router.get("/me")
async def me(user: CurrentUser) -> Me:
    return Me.model_validate(user, from_attributes=True)
