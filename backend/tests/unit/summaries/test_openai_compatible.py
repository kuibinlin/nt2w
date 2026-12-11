"""WI-012 C5, C6: the request the adapter sends and how it reads the reply, against a fake server."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from nt2w.summaries.chat_model import (
    ChatMessage,
    ChatModelError,
    ChatModelFailed,
    ChatModelNotReady,
    ChatModelUnavailable,
)
from nt2w.summaries.openai_compatible import OpenAICompatibleChatModel

MESSAGES = [
    ChatMessage(role="system", content="Summarise the data."),
    ChatMessage(role="user", content='{"transcript": "Hello."}'),
]


def completion(content: str | None, finish_reason: str = "stop") -> dict[str, Any]:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": finish_reason,
            }
        ],
    }


def complete_against(
    answer: Callable[[httpx2.Request], httpx2.Response], max_output_tokens: int = 512
) -> str:
    model = OpenAICompatibleChatModel(
        base_url="http://model-server:11434/v1/",
        name="example-model:7b-q4",
        context_tokens=8192,
        timeout_seconds=30,
        transport=httpx2.MockTransport(answer),
    )
    return asyncio.run(model.complete(MESSAGES, max_output_tokens=max_output_tokens))


def test_c6_sends_one_chat_completion_request_without_tools() -> None:
    requests: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(200, json=completion("  The summary.\n"))

    reply = complete_against(answer, max_output_tokens=512)

    assert reply == "The summary."
    [request] = requests
    assert request.method == "POST"
    assert str(request.url) == "http://model-server:11434/v1/chat/completions"
    assert "authorization" not in request.headers
    assert json.loads(request.content) == {
        "model": "example-model:7b-q4",
        "messages": [
            {"role": "system", "content": "Summarise the data."},
            {"role": "user", "content": '{"transcript": "Hello."}'},
        ],
        "max_tokens": 512,
        "temperature": 0,
        "stream": False,
    }


def test_c6_the_timeout_setting_bounds_the_reply() -> None:
    seen: list[dict[str, Any]] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.extensions["timeout"])
        return httpx2.Response(200, json=completion("Fine."))

    complete_against(answer)

    assert seen[0]["read"] == 30
    assert seen[0]["connect"] == 10


@pytest.mark.parametrize(
    "error",
    [httpx2.ReadTimeout("slow"), httpx2.RemoteProtocolError("broken off")],
    ids=["timeout", "broken-off"],
)
def test_c6_a_slow_server_or_a_broken_reply_is_unavailable(error: Exception) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        raise error

    with pytest.raises(ChatModelUnavailable) as raised:
        complete_against(answer)

    assert not isinstance(raised.value, ChatModelNotReady)


@pytest.mark.parametrize(
    "error",
    [httpx2.ConnectError("refused"), httpx2.ConnectTimeout("no answer")],
    ids=["refused", "connect-timeout"],
)
def test_c6_a_server_that_cannot_be_reached_is_not_ready(error: Exception) -> None:
    """Ollama not started, with the default model set: summaries wait instead of failing for good."""

    def answer(request: httpx2.Request) -> httpx2.Response:
        raise error

    with pytest.raises(ChatModelNotReady, match="could not be reached"):
        complete_against(answer)


@pytest.mark.parametrize("status", [408, 429, 500, 503])
def test_c6_a_busy_or_broken_server_is_unavailable(status: int) -> None:
    with pytest.raises(ChatModelUnavailable, match=str(status)):
        complete_against(lambda request: httpx2.Response(status, json={"error": "busy"}))


@pytest.mark.parametrize("status", [401, 403, 404])
def test_c6_a_server_refusing_every_request_is_not_ready(status: int) -> None:
    """A model not pulled yet must not fail every video for good: not ready is a kind of unavailable."""
    with pytest.raises(ChatModelNotReady, match=str(status)) as raised:
        complete_against(lambda request: httpx2.Response(status, json={"error": "no such model"}))

    assert isinstance(raised.value, ChatModelUnavailable)


@pytest.mark.parametrize("status", [400, 413, 422])
def test_c6_a_refused_request_has_failed(status: int) -> None:
    with pytest.raises(ChatModelFailed, match=str(status)):
        complete_against(lambda request: httpx2.Response(status, json={"error": "no such model"}))


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b'{"choices": []}',
        b'{"choices": [{"message": {"content": 7}}]}',
        b"[]",
    ],
)
def test_c6_a_malformed_reply_has_failed_without_quoting_it(body: bytes) -> None:
    with pytest.raises(ChatModelFailed) as failed:
        complete_against(lambda request: httpx2.Response(200, content=body))

    assert failed.value.__cause__ is None
    assert "choices" not in str(failed.value)


@pytest.mark.parametrize("content", [None, "", "  \n"])
def test_c6_an_empty_reply_has_failed(content: str | None) -> None:
    with pytest.raises(ChatModelFailed, match="empty"):
        complete_against(lambda request: httpx2.Response(200, json=completion(content)))


def test_c6_a_reply_cut_off_at_the_output_limit_has_failed() -> None:
    """A cut-off summary must not be stored as if it were complete."""
    with pytest.raises(ChatModelFailed, match="cut off"):
        complete_against(
            lambda request: httpx2.Response(200, json=completion("Half a sen", "length"))
        )


def test_c6_errors_never_quote_the_prompt_or_the_reply() -> None:
    secret_words = "Hello."

    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500, json={"error": f"could not process {secret_words}"})

    with pytest.raises(ChatModelError) as failed:
        complete_against(answer)

    assert secret_words not in str(failed.value)


def test_c6_a_redirect_is_not_followed() -> None:
    """The transcript goes to the configured server only, never on to where it points."""
    requests: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(307, headers={"location": "http://elsewhere.example/v1/chat"})

    with pytest.raises(ChatModelFailed, match="307"):
        complete_against(answer)

    assert len(requests) == 1


def test_c6_a_reply_that_cannot_be_decoded_has_failed() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200, headers={"content-encoding": "gzip"}, content=b"not gzip at all"
        )

    with pytest.raises(ChatModelFailed, match="could not be read"):
        complete_against(answer)
