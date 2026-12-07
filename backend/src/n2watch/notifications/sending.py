"""Sending one message to one destination, and to the platform's own host only (spec §17.7).

Every message goes through `send`, with a client from `platform_client`:
HTTPS to the notifier's host and nowhere else, no redirects followed, no proxy
taken from the environment, and a bounded wait. The platform's answer becomes
our own result: sent, worth retrying, or refused for good. Nothing that is
returned or logged carries the destination's secret.
"""

import re
from http import HTTPStatus

import httpx2
import structlog

from n2watch.notifications.notifier import (
    Notifier,
    PermanentFailure,
    RetryableFailure,
    SendResult,
    Sent,
)

logger = structlog.stdlib.get_logger(__name__)

# A platform that does not accept a connection in this time is not coming.
CONNECT_TIMEOUT_SECONDS = 5.0

# How much of a platform's own explanation is shown.
MAX_PROVIDER_TEXT_LENGTH = 200

# The longest wait a platform may ask for that is passed on.
MAX_RETRY_AFTER_SECONDS = 24 * 60 * 60

CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]+")


def platform_client(
    timeout_seconds: float, transport: httpx2.AsyncBaseTransport | None = None
) -> httpx2.AsyncClient:
    """The client every notification is sent with. Tests pass a fake platform as `transport`."""
    return httpx2.AsyncClient(
        transport=transport,
        timeout=httpx2.Timeout(timeout_seconds, connect=CONNECT_TIMEOUT_SECONDS),
        # A redirect could lead anywhere, an internal address included.
        follow_redirects=False,
        # No HTTP(S)_PROXY from the environment: the message goes to the platform.
        trust_env=False,
    )


async def send(notifier: Notifier, text: str, client: httpx2.AsyncClient) -> SendResult:
    """Post `text` to the notifier's destination, and say how it went."""
    platform = notifier.platform_name
    request = notifier.message_request(text)
    url = request.url
    # The adapters build their URLs with their own host; this check makes sure
    # no adapter, now or later, can be talked into another one.
    if url.scheme != "https" or url.host != notifier.host or url.port is not None:
        logger.error("notification refused: not the platform's host", platform=platform)
        return PermanentFailure(f"N2Watch sends to {platform} only at {notifier.host}.")

    try:
        response = await client.post(url, json=dict(request.body))
    except httpx2.TimeoutException:
        return RetryableFailure(f"{platform} did not answer in time. Try again in a few minutes.")
    except httpx2.RequestError as error:
        # A broken connection, or an answer that could not be decoded. The
        # error's own text is not used: it may quote the address.
        logger.warning("platform unreachable", platform=platform, error=type(error).__name__)
        return RetryableFailure(f"{platform} could not be reached. Try again in a few minutes.")

    status = response.status_code
    if response.is_success:
        return Sent()
    if response.is_redirect:
        return PermanentFailure(
            f"{platform} answered with a redirect (HTTP {status}), which N2Watch does not "
            "follow. Check the destination, or remove it and add it again."
        )
    if status in (HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.TOO_MANY_REQUESTS) or status >= 500:
        return RetryableFailure(
            f"{platform} is busy or failing (HTTP {status}). Try again in a few minutes.",
            _retry_after_seconds(response, notifier),
        )
    provider_text = _shown_safely(notifier.provider_says(response), notifier.secrets())
    said = f": “{provider_text}”." if provider_text else "."
    # A destination cannot be edited, so the way out of a refusal is to fix it on
    # the platform's side or to add it again with the right details.
    return PermanentFailure(
        f"{platform} refused the message (HTTP {status}){said} Check this destination "
        f"in {platform}, or remove it and add it again."
    )


def _retry_after_seconds(response: httpx2.Response, notifier: Notifier) -> int | None:
    """The wait the platform asked for: Retry-After in seconds, or else what its answer's body says."""
    value = response.headers.get("retry-after", "")
    if value.isascii() and value.isdigit():
        seconds: int | None = int(value)
    else:
        seconds = notifier.retry_after_seconds(response)
    return None if seconds is None else min(seconds, MAX_RETRY_AFTER_SECONDS)


def _shown_safely(provider_text: str, secrets: list[str]) -> str:
    """A platform's words, short, on one line, with any of the destination's secrets hidden.

    The longest secrets are hidden first, so that a secret inside a longer one
    (a token inside its URL) does not leave the rest of the longer one behind.
    """
    text = CONTROL_CHARACTERS.sub(" ", provider_text)
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, "[hidden]")
    text = " ".join(text.split())
    if len(text) > MAX_PROVIDER_TEXT_LENGTH:
        text = text[: MAX_PROVIDER_TEXT_LENGTH - 1] + "…"
    return text
