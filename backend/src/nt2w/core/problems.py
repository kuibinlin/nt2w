"""Errors as RFC 9457 problem details, the one error format of the API (ADR-0002).

Every error response is `application/problem+json`:

    {"type": "about:blank", "title": "Not Found", "status": 404,
     "detail": "...", "code": "not_found", "request_id": "..."}

`code` is stable and meant for programs; `title` and `detail` are for people.
A validation error adds `errors`, one entry per field at fault. Something that
exists but is not the user's is answered exactly like something that does not
exist (`not_found`).
"""

from collections.abc import Mapping
from enum import StrEnum
from http import HTTPStatus
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

PROBLEM_MEDIA_TYPE = "application/problem+json"

logger = structlog.stdlib.get_logger(__name__)


class ProblemCode(StrEnum):
    NOT_FOUND = "not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    NOT_AUTHENTICATED = "not_authenticated"
    INVALID_CREDENTIALS = "invalid_credentials"
    ACCOUNT_NOT_ACTIVE = "account_not_active"
    TOO_MANY_ATTEMPTS = "too_many_attempts"
    CROSS_SITE_REQUEST = "cross_site_request"
    NOT_PERMITTED = "not_permitted"
    PASSWORD_CHANGE_REQUIRED = "password_change_required"
    WRONG_PASSWORD = "wrong_password"
    ACCOUNT_TAKEN = "account_taken"
    INVALID_STATE = "invalid_state"
    LAST_ADMINISTRATOR = "last_administrator"
    INVALID_CHANNEL_LINK = "invalid_channel_link"
    CHANNEL_NOT_FOUND = "channel_not_found"
    YOUTUBE_UNAVAILABLE = "youtube_unavailable"
    ALREADY_SUBSCRIBED = "already_subscribed"
    NOTIFICATIONS_NOT_CONFIGURED = "notifications_not_configured"
    TOO_MANY_TESTS = "too_many_tests"
    SEARCH_TIMED_OUT = "search_timed_out"
    SUBSCRIPTION_PAUSED = "subscription_paused"
    NO_CHANNELS_TO_CHECK = "no_channels_to_check"
    TOO_MANY_SYNCS = "too_many_syncs"
    CHANNEL_FOLLOWED = "channel_followed"
    CHANNEL_LIMIT_REACHED = "channel_limit_reached"
    TOO_MANY_FOLLOWS = "too_many_follows"
    TOO_MANY_REQUESTS = "too_many_requests"
    BAD_REQUEST = "bad_request"
    VALIDATION_FAILED = "validation_failed"
    INTERNAL_ERROR = "internal_error"


class FieldError(BaseModel):
    field: str
    """Dotted path to the field, e.g. `body.email` or `query.limit`."""
    message: str


class Problem(BaseModel):
    type: str = "about:blank"
    title: str
    status: int
    detail: str
    code: ProblemCode
    request_id: str | None = None
    errors: list[FieldError] | None = None


class ProblemError(Exception):
    """Raise from a route or a route's dependency to answer with a problem.

    Service functions do not raise it: they are called by workers too, so they
    raise errors in the domain's terms, and the route turns those into problems.
    """

    def __init__(
        self,
        status: HTTPStatus,
        code: ProblemCode,
        detail: str,
        headers: Mapping[str, str] | None = None,
        errors: list[FieldError] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.headers = headers
        self.errors = errors


def problem_response(
    status: HTTPStatus,
    code: ProblemCode,
    detail: str,
    errors: list[FieldError] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    problem = Problem(
        title=status.phrase,
        status=status,
        detail=detail,
        code=code,
        # Bound by the request middleware (core/request_context.py) for every request.
        request_id=structlog.contextvars.get_contextvars().get("request_id"),
        errors=errors,
    )
    return JSONResponse(
        problem.model_dump(mode="json", exclude_none=True),
        status_code=status,
        media_type=PROBLEM_MEDIA_TYPE,
        headers=headers,
    )


# The problem code and detail for each status Starlette raises itself: an unknown
# path, or a method the path does not accept.
_FRAMEWORK_CODES = {
    HTTPStatus.NOT_FOUND: (ProblemCode.NOT_FOUND, "Nothing exists at this address."),
    HTTPStatus.METHOD_NOT_ALLOWED: (
        ProblemCode.METHOD_NOT_ALLOWED,
        "This address does not accept that method.",
    ),
}


def install_problem_handlers(app: FastAPI) -> None:
    """Answer every error the application raises with a problem."""

    @app.exception_handler(ProblemError)
    async def from_problem_error(_: Request, error: ProblemError) -> JSONResponse:
        return problem_response(
            error.status, error.code, error.detail, error.errors, headers=error.headers
        )

    @app.exception_handler(HTTPException)
    async def from_http_exception(_: Request, error: HTTPException) -> JSONResponse:
        # Raised by the framework itself: an unknown path, a wrong method, a body
        # that cannot be parsed or is too large. Its headers (Allow on a 405) are kept.
        status = HTTPStatus(error.status_code)
        if status.is_server_error:
            logger.error("framework error", status=error.status_code)
            return internal_error_response()
        code, detail = _FRAMEWORK_CODES.get(
            status, (ProblemCode.BAD_REQUEST, "The request could not be processed.")
        )
        return problem_response(status, code, detail, headers=error.headers)

    @app.exception_handler(RequestValidationError)
    async def from_validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        # Each error names its field and says what is wrong; the rejected input
        # is not repeated, since it could be a password. A custom validator's
        # message must not quote the value either: it is sent as written.
        errors = [
            FieldError(field=".".join(str(part) for part in detail["loc"]), message=detail["msg"])
            for detail in error.errors()
        ]
        return problem_response(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            ProblemCode.VALIDATION_FAILED,
            "Some fields are missing or invalid.",
            errors,
        )


def internal_error_response() -> JSONResponse:
    """The answer to an unexpected failure: nothing about its cause leaves the server."""
    return problem_response(
        HTTPStatus.INTERNAL_SERVER_ERROR, ProblemCode.INTERNAL_ERROR, "Something went wrong."
    )


def problem_schema_responses() -> dict[int | str, dict[str, Any]]:
    """The problem schema for the OpenAPI document, so that clients get its type."""
    return {"default": {"model": Problem, "description": "An error, as RFC 9457 problem details"}}
