"""Give each HTTP request an ID, attach it to the request's log lines, and log one access line.

The ID is returned in the X-Request-ID response header, so that a user's report
of a failed request can be matched with its log lines. An exception that
nothing else handled is logged here, with the ID, and answered with a problem.
"""

import re
import time
import uuid

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from n2watch.core.problems import internal_error_response

REQUEST_ID_HEADER = "X-Request-ID"

# An incoming ID is kept only when it is a short, plain token: anything else
# (spaces, quotes, line breaks) could forge or break a log line.
_WELL_FORMED_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")

logger = structlog.stdlib.get_logger(__name__)


def request_id_from(header_value: str | None) -> str:
    """The incoming ID if it is well formed, otherwise a new random one."""
    if header_value is not None and _WELL_FORMED_REQUEST_ID.fullmatch(header_value):
        return header_value
    return uuid.uuid4().hex


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = request_id_from(Headers(scope=scope).get(REQUEST_ID_HEADER))
        status_code = 500
        response_started = False
        started = time.perf_counter()

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                status_code = message["status"]
                response_started = True
                MutableHeaders(scope=message).append(REQUEST_ID_HEADER, request_id)
            await send(message)

        with structlog.contextvars.bound_contextvars(request_id=request_id):
            try:
                await self.app(scope, receive, send_with_request_id)
            except Exception:  # the handler of last resort: log it, answer 500
                logger.exception("unhandled error")
                if response_started:
                    raise  # too late to answer; the server closes the connection
                await internal_error_response()(scope, receive, send_with_request_id)
            finally:
                # The path without its query string, which can carry search text.
                logger.info(
                    "request",
                    method=scope["method"],
                    path=scope["path"],
                    status=status_code,
                    duration_ms=round((time.perf_counter() - started) * 1000),
                )
