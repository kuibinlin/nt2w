"""Signing in and out, who is signed in, changing one's password, and asking for an account."""

from datetime import timedelta
from http import HTTPStatus

from fastapi import APIRouter, Response

from nt2w.accounts import administration, service
from nt2w.accounts.dependencies import Passwords, RegistrationAttempts, SignInAttempts
from nt2w.accounts.schemas import (
    Me,
    PasswordChange,
    Registration,
    RegistrationRequest,
    SignInRequest,
)
from nt2w.accounts.sessions import (
    SessionToken,
    SignedInUser,
    clear_session_cookie,
    set_session_cookie,
)
from nt2w.accounts.tables import UserRole, UserStatus
from nt2w.accounts.timezones import user_timezone
from nt2w.core.client_limits import LimitedRequest, limited_per_client
from nt2w.core.dependencies import AppSettings, DatabaseSession
from nt2w.core.problems import FieldError, ProblemCode, ProblemError

router = APIRouter(tags=["accounts"])

# The key under which every request for an account is counted: registrations are
# limited in total, as well as per client.
EVERY_REGISTRATION = "every registration"


@router.post(
    "/auth/login",
    status_code=HTTPStatus.NO_CONTENT,
    dependencies=[limited_per_client(LimitedRequest.SIGN_IN)],
)
async def login(
    credentials: SignInRequest,
    response: Response,
    session: DatabaseSession,
    settings: AppSettings,
    passwords: Passwords,
    attempts: SignInAttempts,
    previous_token: SessionToken = None,
) -> None:
    username = service.normalise_username(credentials.username)
    _admit(attempts.admit(username), "Too many failed attempts. Try again later.")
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
        raise ProblemError(
            HTTPStatus.UNAUTHORIZED,
            ProblemCode.INVALID_CREDENTIALS,
            "The username or password is incorrect.",
        ) from None
    except service.AccountNotActive as error:
        attempts.forget(username)
        # Only someone who knows the password learns the account's state.
        raise ProblemError(
            HTTPStatus.FORBIDDEN,
            ProblemCode.ACCOUNT_NOT_ACTIVE,
            "This account is waiting for an administrator's approval. Try again later."
            if error.status == UserStatus.PENDING
            else "This account is not active. An administrator can activate it.",
        ) from None
    attempts.forget(username)
    set_session_cookie(response, token, settings)


@router.post("/auth/logout", status_code=HTTPStatus.NO_CONTENT)
async def logout(
    response: Response, session: DatabaseSession, settings: AppSettings, token: SessionToken = None
) -> None:
    if token:
        await service.sign_out(session, token)
    clear_session_cookie(response, settings)


@router.get("/me")
async def me(user: SignedInUser, session: DatabaseSession, settings: AppSettings) -> Me:
    waiting_accounts = (
        await administration.count_waiting_accounts(session, user)
        if user.role == UserRole.ADMIN
        else None
    )
    return Me(
        id=user.id,
        username=user.username,
        email=user.email,
        role=user.role,
        must_change_password=user.must_change_password,
        waiting_accounts=waiting_accounts,
        timezone=user_timezone(user, settings.default_timezone).key,
    )


@router.post("/auth/password", status_code=HTTPStatus.NO_CONTENT)
async def change_password(
    change: PasswordChange,
    user: SignedInUser,
    session: DatabaseSession,
    passwords: Passwords,
    attempts: SignInAttempts,
    token: SessionToken = None,
) -> None:
    """Replace one's own password; this also ends one's other sessions."""
    # A stolen session must not become a way to guess the password at leisure.
    _admit(attempts.admit(user.username), "Too many wrong passwords. Try again later.")
    try:
        await service.change_password(
            session, passwords, user, token, change.current_password, change.new_password
        )
    except service.WrongPassword:
        raise ProblemError(
            HTTPStatus.FORBIDDEN, ProblemCode.WRONG_PASSWORD, "The current password is incorrect."
        ) from None
    except service.PasswordChangedMeanwhile:
        raise ProblemError(
            HTTPStatus.UNAUTHORIZED,
            ProblemCode.NOT_AUTHENTICATED,
            "An administrator has just reset this password. Sign in with the one they give you.",
        ) from None
    except service.AccountDetailsInvalid as error:
        raise invalid_details_problem(error) from None
    attempts.forget(user.username)


@router.get("/auth/registration")
async def registration(settings: AppSettings) -> Registration:
    return Registration(open=settings.self_registration)


@router.post(
    "/auth/register",
    status_code=HTTPStatus.NO_CONTENT,
    dependencies=[limited_per_client(LimitedRequest.REGISTRATION)],
)
async def register(
    details: RegistrationRequest,
    session: DatabaseSession,
    settings: AppSettings,
    passwords: Passwords,
    attempts: RegistrationAttempts,
) -> None:
    """Ask for an account, which waits for an administrator's approval.

    The answer is the same whether or not the username or email is taken.
    """
    if not settings.self_registration:
        raise ProblemError(
            HTTPStatus.NOT_FOUND, ProblemCode.NOT_FOUND, "Nothing exists at this address."
        )
    _admit(attempts.admit(EVERY_REGISTRATION), "Too many requests for accounts. Try again later.")
    try:
        await service.register(
            session, passwords, details.username, details.email, details.password
        )
    except service.AccountDetailsInvalid as error:
        raise invalid_details_problem(error) from None


def invalid_details_problem(error: service.AccountDetailsInvalid) -> ProblemError:
    """A 422 naming the field, shaped like the framework's own validation errors."""
    return ProblemError(
        HTTPStatus.UNPROCESSABLE_CONTENT,
        ProblemCode.VALIDATION_FAILED,
        "Some fields are missing or invalid.",
        errors=[FieldError(field=f"body.{error.field}", message=error.problem)],
    )


def _admit(retry_after_seconds: int, detail: str) -> None:
    if retry_after_seconds:
        raise ProblemError(
            HTTPStatus.TOO_MANY_REQUESTS,
            ProblemCode.TOO_MANY_ATTEMPTS,
            detail,
            headers={"Retry-After": str(retry_after_seconds)},
        )
