"""Request limits on sign-in, registration and search, counted in Redis (ADR-0020).

Sign-in and registration are counted per client, by network address
(`client_address.py`); search, which needs an account, is counted per signed-in
account. Each has a counter per kind of request in a fixed window: the first
request starts the window, and requests past the limit are refused until it
ends, with `429` and `Retry-After`. Redis is allowed to forget the counters (a
restart, an eviction), which lets requests through rather than refusing them;
for the same reason, a Redis that cannot be reached admits the request and
logs a warning.

These limits come on top of the per-username sign-in limit and the limit on
all requests for an account together, which are kept in the API's memory
(`sliding_window.py`).
"""

import math
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from http import HTTPStatus
from typing import Any

import structlog
from fastapi import Depends, Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from nt2w.core.client_address import client_address
from nt2w.core.dependencies import AppSettings
from nt2w.core.problems import ProblemCode, ProblemError
from nt2w.core.settings import Settings

# Counting must not hold up a sign-in or a search when Redis is slow or away.
REDIS_TIMEOUT_SECONDS = 0.5

KEY_PREFIX = "nt2w:client-limit"

logger = structlog.stdlib.get_logger(__name__)


class LimitedRequest(StrEnum):
    SIGN_IN = "sign-in"
    REGISTRATION = "registration"
    SEARCH = "search"


@dataclass(frozen=True)
class ClientLimit:
    requests: int
    window: timedelta
    refusal: str
    """The first sentence of the refusal; the time to wait follows it."""


def client_limit(kind: LimitedRequest, settings: Settings) -> ClientLimit:
    match kind:
        case LimitedRequest.SIGN_IN:
            return ClientLimit(
                settings.sign_in_client_limit,
                timedelta(minutes=settings.sign_in_client_window_minutes),
                "Too many sign-in attempts from your network just now.",
            )
        case LimitedRequest.REGISTRATION:
            return ClientLimit(
                settings.registration_client_limit,
                timedelta(minutes=settings.registration_client_window_minutes),
                "Too many requests for an account from your network just now.",
            )
        case LimitedRequest.SEARCH:
            return ClientLimit(
                settings.search_account_limit,
                timedelta(minutes=settings.search_account_window_minutes),
                "Too many searches just now.",
            )


class ClientRequestCounter:
    """Each client's requests of each kind, counted in Redis."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    @classmethod
    def connect(cls, redis_url: str) -> ClientRequestCounter:
        """A counter on the Redis at this address; it connects on its first count."""
        return cls(
            Redis.from_url(
                redis_url,
                socket_timeout=REDIS_TIMEOUT_SECONDS,
                socket_connect_timeout=REDIS_TIMEOUT_SECONDS,
            )
        )

    async def admit(self, kind: LimitedRequest, client: str, limit: ClientLimit) -> int:
        """Count this request and return 0, or return the seconds until the client may try again."""
        key = f"{KEY_PREFIX}:{kind}:{client}"
        window_seconds = math.ceil(limit.window.total_seconds())
        try:
            async with self._redis.pipeline(transaction=True) as pipeline:
                pipeline.incr(key)
                # NX: only the window's first request sets its end.
                pipeline.expire(key, window_seconds, nx=True)
                pipeline.ttl(key)
                counted, _, seconds_left = await pipeline.execute()
        except RedisError as error:
            logger.warning(
                "request admitted uncounted: Redis could not be reached",
                limit=str(kind),
                error_type=type(error).__name__,
            )
            return 0
        if int(counted) <= limit.requests:
            return 0
        return max(1, int(seconds_left))

    async def close(self) -> None:
        await self._redis.aclose()


def limited_per_client(kind: LimitedRequest) -> Any:
    """A route dependency that refuses a client's requests of this kind past its limit.

    Off while `NT2W_TRUSTED_PROXY_HOPS` is 0: every request then comes from
    the frontend, and one counter for everybody would let one person lock
    everyone else out. The per-username and overall limits still hold.

    Typed `Any`, as `Depends` itself is: the result goes in a route's
    `dependencies` list.
    """

    async def admit(request: Request, settings: AppSettings) -> None:
        if settings.trusted_proxy_hops == 0:
            return
        client = client_address(
            request.client.host if request.client else None,
            request.headers.getlist("x-forwarded-for"),
            settings.trusted_proxy_hops,
        )
        await refuse_past_limit(request, settings, kind, client)

    return Depends(admit)


async def refuse_past_limit(
    request: Request, settings: Settings, kind: LimitedRequest, client: str
) -> None:
    """Count this request for `client`, and refuse it with `429` once past the limit of its kind.

    `client` is whatever is counted: a network address, or an account.
    """
    counter: ClientRequestCounter | None = request.app.state.client_request_counter
    if counter is None:
        return  # no Redis, as in tests not about the limits
    limit = client_limit(kind, settings)
    wait_seconds = await counter.admit(kind, client, limit)
    if wait_seconds:
        raise ProblemError(
            HTTPStatus.TOO_MANY_REQUESTS,
            ProblemCode.TOO_MANY_REQUESTS,
            f"{limit.refusal} Try again in {_how_long(wait_seconds)}.",
            headers={"Retry-After": str(wait_seconds)},
        )


def _how_long(seconds: int) -> str:
    if seconds < 60:
        return "1 second" if seconds == 1 else f"{seconds} seconds"
    minutes = math.ceil(seconds / 60)
    return "1 minute" if minutes == 1 else f"{minutes} minutes"
