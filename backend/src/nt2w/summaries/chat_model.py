"""The seam to the language model that writes summaries: what the summary stage needs from a provider.

One adapter exists, for the OpenAI-compatible API (`openai_compatible.py`); tests
use fakes. A provider returns our types and raises only the errors below.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["system", "user"]
    content: str


class ChatModel(Protocol):
    @property
    def name(self) -> str:
        """The model as the server names it; part of each summary's configuration key."""
        ...

    @property
    def context_tokens(self) -> int:
        """How many tokens of prompt and reply together the model is served with."""
        ...

    async def complete(self, messages: Sequence[ChatMessage], *, max_output_tokens: int) -> str:
        """The model's reply to the messages, as repeatable as the provider allows.

        Raises:
            ChatModelUnavailable: the server timed out, was busy or broke off the reply.
            ChatModelNotReady: no server could be reached, or it refuses every request, such as for a model it lacks.
            ChatModelFailed: the server answered, but without a usable, complete reply.
        """
        ...


class ChatModelError(Exception):
    """The chat model gave no reply. Messages never quote the prompt or the reply."""


class ChatModelUnavailable(ChatModelError):
    """Trying again later may work."""


class ChatModelNotReady(ChatModelUnavailable):
    """No server could be reached, or it refuses every request (no such model, not allowed), until the operator acts.

    Not the fault of any one video: worth an alert, and a retry once it is fixed.
    """


class ChatModelFailed(ChatModelError):
    """Trying again unchanged is not expected to help."""
