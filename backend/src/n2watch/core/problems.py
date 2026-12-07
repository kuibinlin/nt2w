"""Errors as RFC 9457 problem details, the one error format of the API (ADR-0002).

Every error response is `application/problem+json`:

    {"type": "about:blank", "title": "Not Found", "status": 404,
     "detail": "...", "code": "not_found", "request_id": "..."}

`code` is stable and meant for programs; `title` and `detail` are for people.
A validation error adds `errors`, one entry per field at fault. Something that
exists but is not the user's is answered exactly like something that does not
exist (`not_found`).
"""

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
    """Raise from a route or service function to answer with a problem."""

    def __init__(self, status: HTTPStatus, code: ProblemCode, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


def problem_response(
    status: HTTPStatus,
    code: ProblemCode,
    detail: str,
    errors: list[FieldError] | None = None,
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
    )


# Status codes Starlette raises itself (unknown path, wrong method) and their codes.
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
        return problem_response(error.status, error.code, error.detail)

    @app.exception_handler(HTTPException)
    async def from_http_exception(_: Request, error: HTTPException) -> JSONResponse:
        status = HTTPStatus(error.status_code)
        if status not in _FRAMEWORK_CODES:
            # Only Starlette's own 404 and 405 should arrive here; anything else is a bug.
            logger.error("unexpected HTTPException", status=error.status_code)
            return internal_error_response()
        code, detail = _FRAMEWORK_CODES[status]
        return problem_response(status, code, detail)

    @app.exception_handler(RequestValidationError)
    async def from_validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        # Each error names its field and says what is wrong; the rejected input
        # is not repeated, since it could be a password.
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
