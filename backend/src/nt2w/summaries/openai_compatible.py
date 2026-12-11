"""A chat model behind an OpenAI-compatible chat completions API, such as Ollama's (ADR-0006)."""

from collections.abc import Sequence
from http import HTTPStatus

import httpx2
from pydantic import BaseModel, Field, ValidationError

from nt2w.summaries.chat_model import (
    ChatMessage,
    ChatModelFailed,
    ChatModelNotReady,
    ChatModelUnavailable,
)

# A server that does not accept a connection in this time is not coming.
CONNECT_TIMEOUT_SECONDS = 10.0

# Answers that say the server is busy or slow: try again later.
UNAVAILABLE_STATUSES = {HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.TOO_MANY_REQUESTS}

# Answers that say no request will succeed until the operator acts: the model
# is not on the server (Ollama answers 404 until it is pulled), or access is refused.
NOT_READY_STATUSES = {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN, HTTPStatus.NOT_FOUND}

# Summaries should be faithful and the same on every run, not creative.
TEMPERATURE = 0


class _ReplyMessage(BaseModel):
    content: str | None = None


class _Choice(BaseModel):
    message: _ReplyMessage
    finish_reason: str | None = None


class _ChatCompletion(BaseModel):
    """The part of the reply we read; the server may send more."""

    choices: list[_Choice] = Field(min_length=1)


class OpenAICompatibleChatModel:
    """Sends one chat completion request per call; no tools are offered and nothing is streamed."""

    def __init__(
        self,
        *,
        base_url: str,
        name: str,
        context_tokens: int,
        timeout_seconds: float,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._completions_url = base_url.rstrip("/") + "/chat/completions"
        self._name = name
        self._context_tokens = context_tokens
        self._timeout = httpx2.Timeout(timeout_seconds, connect=CONNECT_TIMEOUT_SECONDS)
        self._transport = transport

    @property
    def name(self) -> str:
        return self._name

    @property
    def context_tokens(self) -> int:
        return self._context_tokens

    async def complete(self, messages: Sequence[ChatMessage], *, max_output_tokens: int) -> str:
        request = {
            "model": self._name,
            "messages": [
                {"role": message.role, "content": message.content} for message in messages
            ],
            "max_tokens": max_output_tokens,
            "temperature": TEMPERATURE,
            "stream": False,
        }
        # trust_env=False: no proxy from the environment, so the transcript goes
        # only to the configured server (spec §12, privacy).
        async with httpx2.AsyncClient(
            transport=self._transport, timeout=self._timeout, trust_env=False
        ) as client:
            try:
                response = await client.post(self._completions_url, json=request)
            except (httpx2.ConnectError, httpx2.ConnectTimeout) as error:
                # No server is listening there, such as Ollama not started:
                # every request fails the same way until the operator starts it.
                raise ChatModelNotReady(
                    f"the model server could not be reached ({type(error).__name__})"
                ) from error
            except httpx2.TransportError as error:
                raise ChatModelUnavailable(
                    f"the model server did not answer ({type(error).__name__})"
                ) from error
            except httpx2.RequestError as error:
                # Any other failure to read the reply, such as a body that cannot be decoded.
                raise ChatModelFailed(
                    f"the reply could not be read ({type(error).__name__})"
                ) from error

        if response.status_code in UNAVAILABLE_STATUSES or response.status_code >= 500:
            raise ChatModelUnavailable(f"the model server answered HTTP {response.status_code}")
        if response.status_code in NOT_READY_STATUSES:
            raise ChatModelNotReady(f"the model server answered HTTP {response.status_code}")
        if not response.is_success:
            raise ChatModelFailed(f"the model server answered HTTP {response.status_code}")

        try:
            completion = _ChatCompletion.model_validate_json(response.content)
        except ValidationError:
            # Not chained: pydantic's message quotes the reply.
            raise ChatModelFailed("the reply is not a chat completion") from None
        choice = completion.choices[0]
        if choice.finish_reason == "length":
            raise ChatModelFailed(f"the reply was cut off at {max_output_tokens} tokens")
        content = (choice.message.content or "").strip()
        if not content:
            raise ChatModelFailed("the reply is empty")
        return content
