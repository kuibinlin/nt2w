"""WI-016 C4, C5: a message goes to the platform's own host only, and each answer becomes our result.

The platforms are `httpx2.MockTransport`s; nothing leaves this machine.
"""

import dataclasses
from collections.abc import Callable
from http import HTTPStatus

import httpx2
import pytest

from n2watch.notifications.notifier import (
    Notifier,
    PermanentFailure,
    RetryableFailure,
    SendResult,
    Sent,
)
from n2watch.notifications.platforms import Platform, notifier_for
from n2watch.notifications.sending import platform_client, send
from n2watch.notifications.slack import SlackNotifier
from tests.conftest import CapturedLogs

BOT_TOKEN = "123456789:AAExampleExampleExampleExample_-123"
SLACK_URL = "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx"
GOOGLE_CHAT_URL = (
    "https://chat.googleapis.com/v1/spaces/AAAAexample1/messages"
    "?key=AIzaExampleKey-_0123456789&token=exampleToken-_0123456789%3D"
)

NOTIFIERS = {
    "telegram": notifier_for(
        Platform.TELEGRAM, {"bot_token": BOT_TOKEN, "chat_id": "-1001234567890"}
    ),
    "google_chat": notifier_for(Platform.GOOGLE_CHAT, {"webhook_url": GOOGLE_CHAT_URL}),
    "slack": notifier_for(Platform.SLACK, {"webhook_url": SLACK_URL}),
}


class Platforms:
    """Records every request and answers each with `answer`."""

    def __init__(self, answer: Callable[[httpx2.Request], httpx2.Response]) -> None:
        self.requests: list[httpx2.Request] = []
        self._answer = answer

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self._answer(request)


async def sent_with(
    notifier: Notifier, answer: Callable[[httpx2.Request], httpx2.Response]
) -> tuple[SendResult, Platforms]:
    platforms = Platforms(answer)
    async with platform_client(5, httpx2.MockTransport(platforms.handle)) as client:
        result = await send(notifier, "N2Watch | Test message", client)
    return result, platforms


# C4: only the platform's host, over HTTPS, no redirects, no proxies


@pytest.mark.parametrize("platform", NOTIFIERS)
async def test_c4_each_platform_is_sent_one_post_to_its_own_host_over_https(platform: str) -> None:
    result, platforms = await sent_with(NOTIFIERS[platform], lambda _: httpx2.Response(200))

    assert result == Sent()
    (request,) = platforms.requests
    assert request.method == "POST"
    assert request.url.scheme == "https"
    assert request.url.port is None
    assert request.url.host == NOTIFIERS[platform].host
    assert b"N2Watch | Test message" in request.content


def test_c4_the_requests_go_where_each_platform_documents() -> None:
    telegram = NOTIFIERS["telegram"].message_request("hello")
    assert str(telegram.url) == f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    assert telegram.body == {
        "chat_id": "-1001234567890",
        "text": "hello",
        "link_preview_options": {"is_disabled": True},
    }
    assert str(NOTIFIERS["slack"].message_request("hello").url) == SLACK_URL
    assert str(NOTIFIERS["google_chat"].message_request("hello").url) == GOOGLE_CHAT_URL


async def test_c4_a_notifier_pointed_at_another_host_is_refused_before_any_request() -> None:
    class Diverted(SlackNotifier):
        host = "evil.example"

    slack = NOTIFIERS["slack"]
    assert isinstance(slack, SlackNotifier)
    diverted = Diverted(**dataclasses.asdict(slack))

    result, platforms = await sent_with(diverted, lambda _: httpx2.Response(200))

    assert isinstance(result, PermanentFailure)
    assert platforms.requests == []


async def test_c4_a_redirect_is_not_followed_and_is_a_permanent_failure() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.url.host != "hooks.slack.com":
            raise AssertionError("the redirect was followed")
        return httpx2.Response(
            HTTPStatus.TEMPORARY_REDIRECT, headers={"location": "http://169.254.169.254/latest"}
        )

    result, platforms = await sent_with(NOTIFIERS["slack"], answer)

    assert isinstance(result, PermanentFailure)
    assert "redirect" in result.reason
    assert len(platforms.requests) == 1


async def test_c4_proxies_from_the_environment_are_ignored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.evil.example:3128")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.evil.example:3128")

    # Built without a test transport: httpx2 reads proxies from the environment
    # only then. `_transport_for_url` is private, but it is the one place that
    # says whether a request would go through a proxy; a default client fails this.
    async with platform_client(5) as client:
        for host in ("api.telegram.org", "chat.googleapis.com", "hooks.slack.com"):
            transport = client._transport_for_url(httpx2.URL(f"https://{host}/"))  # noqa: SLF001 - see above
            assert transport is client._transport  # noqa: SLF001 - see above
        assert client.follow_redirects is False


# C5: each answer becomes our own result


@pytest.mark.parametrize("platform", NOTIFIERS)
@pytest.mark.parametrize(
    ("status", "retryable"),
    [
        (HTTPStatus.REQUEST_TIMEOUT, True),
        (HTTPStatus.TOO_MANY_REQUESTS, True),
        (HTTPStatus.INTERNAL_SERVER_ERROR, True),
        (HTTPStatus.SERVICE_UNAVAILABLE, True),
        (HTTPStatus.BAD_REQUEST, False),
        (HTTPStatus.UNAUTHORIZED, False),
        (HTTPStatus.FORBIDDEN, False),
        (HTTPStatus.NOT_FOUND, False),
        (HTTPStatus.GONE, False),
    ],
)
async def test_c5_an_answer_is_retryable_or_permanent_by_its_status(
    platform: str, status: int, retryable: bool
) -> None:
    result, _ = await sent_with(NOTIFIERS[platform], lambda _: httpx2.Response(status))

    expected = RetryableFailure if retryable else PermanentFailure
    assert isinstance(result, expected)
    assert str(status) in result.reason


async def test_c5_retry_after_is_passed_on_when_it_is_a_number_of_seconds() -> None:
    def answer(seconds: str) -> Callable[[httpx2.Request], httpx2.Response]:
        return lambda _: httpx2.Response(429, headers={"retry-after": seconds})

    asked, _ = await sent_with(NOTIFIERS["slack"], answer("30"))
    unreadable, _ = await sent_with(NOTIFIERS["slack"], answer("Wed, 21 Oct 2026 07:28:00 GMT"))
    huge, _ = await sent_with(NOTIFIERS["slack"], answer("9" * 30))

    assert isinstance(asked, RetryableFailure)
    assert asked.retry_after_seconds == 30
    assert isinstance(unreadable, RetryableFailure)
    assert unreadable.retry_after_seconds is None
    assert isinstance(huge, RetryableFailure)
    assert huge.retry_after_seconds == 24 * 60 * 60


async def test_c3_telegrams_retry_after_in_the_body_is_passed_on_when_no_header_gives_one() -> None:
    """WI-022 C3: Telegram answers a 429 with {"parameters": {"retry_after": 35}}, often without a header."""

    def answer(
        body: object, headers: dict[str, str] | None = None
    ) -> Callable[..., httpx2.Response]:
        return lambda _: httpx2.Response(429, json=body, headers=headers)

    from_body, _ = await sent_with(
        NOTIFIERS["telegram"], answer({"ok": False, "parameters": {"retry_after": 35}})
    )
    header_first, _ = await sent_with(
        NOTIFIERS["telegram"],
        answer({"ok": False, "parameters": {"retry_after": 35}}, {"retry-after": "7"}),
    )
    unreadable, _ = await sent_with(
        NOTIFIERS["telegram"], answer({"ok": False, "parameters": {"retry_after": "soon"}})
    )
    not_telegram, _ = await sent_with(
        NOTIFIERS["slack"], answer({"ok": False, "parameters": {"retry_after": 35}})
    )

    assert isinstance(from_body, RetryableFailure)
    assert from_body.retry_after_seconds == 35
    assert isinstance(header_first, RetryableFailure)
    assert header_first.retry_after_seconds == 7
    assert isinstance(unreadable, RetryableFailure)
    assert unreadable.retry_after_seconds is None
    assert isinstance(not_telegram, RetryableFailure)
    assert not_telegram.retry_after_seconds is None


@pytest.mark.parametrize(
    "error",
    [
        httpx2.ConnectError("refused"),
        httpx2.ConnectTimeout("slow"),
        httpx2.ReadTimeout("slow"),
        httpx2.RemoteProtocolError("broken"),
        httpx2.DecodingError("an answer that is not the gzip it says it is"),
    ],
)
async def test_c5_an_unreachable_or_slow_platform_is_worth_trying_again(error: Exception) -> None:
    def fail(_: httpx2.Request) -> httpx2.Response:
        raise error

    result, _ = await sent_with(NOTIFIERS["telegram"], fail)

    assert isinstance(result, RetryableFailure)
    # Our own words, which name the platform; the error's text may quote the address.
    # Whether to try again is the caller's to say (the test message route does).
    assert result.reason.startswith("Telegram ")
    assert str(error) not in result.reason


@pytest.mark.parametrize(
    ("platform", "answer", "shown"),
    [
        (
            "telegram",
            httpx2.Response(400, json={"ok": False, "description": "Bad Request: chat not found"}),
            "Telegram refused the message (HTTP 400): “Bad Request: chat not found”. "
            "Check this destination in Telegram, or remove it and add it again.",
        ),
        (
            "slack",
            httpx2.Response(404, text="no_service"),
            "Slack refused the message (HTTP 404): “no_service”. "
            "Check this destination in Slack, or remove it and add it again.",
        ),
        (
            "google_chat",
            httpx2.Response(403, json={"error": {"message": "Webhooks are disabled."}}),
            "Google Chat refused the message (HTTP 403): “Webhooks are disabled.”. "
            "Check this destination in Google Chat, or remove it and add it again.",
        ),
        (
            "slack",
            httpx2.Response(400, text=""),
            "Slack refused the message (HTTP 400). "
            "Check this destination in Slack, or remove it and add it again.",
        ),
    ],
)
async def test_c5_a_refusal_shows_the_platforms_own_words(
    platform: str, answer: httpx2.Response, shown: str
) -> None:
    result, _ = await sent_with(NOTIFIERS[platform], lambda _: answer)

    assert result == PermanentFailure(shown)


@pytest.mark.parametrize("platform", NOTIFIERS)
async def test_ac24_a_platform_quoting_the_secret_back_does_not_get_it_shown(platform: str) -> None:
    notifier = NOTIFIERS[platform]
    quoted = " ".join(notifier.secrets())
    long_noise = "x" * 500

    result, _ = await sent_with(
        notifier, lambda _: httpx2.Response(401, text=f"bad\n\x1b[31m {quoted} {long_noise}")
    )

    assert isinstance(result, PermanentFailure)
    for secret in notifier.secrets():
        assert secret not in result.reason
    assert "[hidden]" in result.reason
    assert "\x1b" not in result.reason
    # At most 200 characters of the platform's words, inside our own two sentences.
    assert len(result.reason) < 350


async def test_ac24_sending_logs_no_address_and_no_secret(captured_logs: CapturedLogs) -> None:
    for notifier in NOTIFIERS.values():
        await sent_with(notifier, lambda _: httpx2.Response(200))

        def unreachable(request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ConnectError(f"cannot reach {request.url}")

        await sent_with(notifier, unreachable)

    for notifier in NOTIFIERS.values():
        for secret in notifier.secrets():
            assert secret not in captured_logs.text()
