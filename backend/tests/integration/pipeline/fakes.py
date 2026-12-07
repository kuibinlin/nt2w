"""A chat model for the pipeline's tests: it replies, fails as scripted, or holds its reply until told."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field

from n2watch.summaries.chat_model import ChatMessage


@dataclass
class ScriptedChatModel:
    """Raises each of `errors` in turn on its first calls, then replies with `reply`.

    When `hold` is given, each call waits for it first, standing in for a model
    that takes minutes; `writing` is set as soon as a call starts.
    """

    name: str = "fake-model:1b"
    context_tokens: int = 8192
    reply: str = "A summary of the video."
    errors: list[Exception] = field(default_factory=list)
    hold: asyncio.Event | None = None
    writing: asyncio.Event = field(default_factory=asyncio.Event)
    calls: int = 0
    prompts: list[Sequence[ChatMessage]] = field(default_factory=list)

    async def complete(self, messages: Sequence[ChatMessage], *, max_output_tokens: int) -> str:
        self.calls += 1
        self.prompts.append(messages)
        self.writing.set()
        if self.hold is not None:
            await self.hold.wait()
        if self.errors:
            raise self.errors.pop(0)
        return self.reply
