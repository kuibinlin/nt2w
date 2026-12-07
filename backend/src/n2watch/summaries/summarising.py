"""Write one summary of a transcript with a chat model, however long the transcript (FR-11).

A transcript that fits the model's context is summarised in one reply. A longer
one is split, at segment boundaries, into parts that fit; the model writes notes
on each part, the notes are combined until they fit one prompt, and the summary
is written from them.
"""

import hashlib
import json
import math
import unicodedata
from collections.abc import Sequence

from n2watch.summaries.chat_model import ChatMessage, ChatModel
from n2watch.summaries.prompts import (
    LANGUAGE_NAMES,
    PROMPT_REVISION,
    combined_notes_messages,
    part_notes_messages,
    summary_from_notes_messages,
    summary_messages,
)

# Room kept for every reply. The prompts ask for well under this; a reply that
# reaches it is cut off and fails rather than being stored (ChatModelFailed).
MAX_OUTPUT_TOKENS = 1024

# Room kept for the instructions, the title and the JSON around the transcript
# or notes. test_prompts.py proves that every prompt fits with it.
PROMPT_ALLOWANCE_TOKENS = 1024

# The model's tokeniser is not at hand, so tokens are estimated high on purpose:
# a wide character (Han, kana, full-width punctuation) as one token, any other
# character as a third of one. Common tokenisers take English at about four
# characters a token. An assumption, not a measurement (OD-12, M3 slice 7).
NARROW_CHARACTERS_PER_TOKEN = 3


# Hexadecimal digits of the transcript's SHA-256 kept in the key: 64 bits, so
# two transcripts of one video practically never share a digest by chance.
TRANSCRIPT_DIGEST_LENGTH = 16


class SummaryImpossible(Exception):
    """This transcript cannot be summarised with this configuration; trying again unchanged will not help."""


def configuration_key(chat_model: ChatModel, segment_texts: Sequence[str]) -> str:
    """Everything besides the language that decides what a summary says; one summary is kept per key.

    The transcript is in it as a digest of its text (spec §17.5, "transcript
    version"), so a summary of a transcript that was since replaced is never
    taken for the new one's.
    """
    transcript_digest = hashlib.sha256(
        json.dumps(list(segment_texts), ensure_ascii=False).encode()
    ).hexdigest()[:TRANSCRIPT_DIGEST_LENGTH]
    return (
        f"model={chat_model.name};prompt={PROMPT_REVISION};"
        f"context={chat_model.context_tokens};transcript={transcript_digest}"
    )


async def summarise(
    chat_model: ChatModel, title: str, language: str, segment_texts: Sequence[str]
) -> str:
    """Ask the model for the transcript's summary, in the transcript's language.

    Raises:
        SummaryImpossible: no text, a language with no summary, or a context too small.
        ChatModelError: from the model, on any call.
    """
    if language not in LANGUAGE_NAMES:
        raise SummaryImpossible(f"summaries are not written in the language {language!r}")
    texts = [text.strip() for text in segment_texts if text.strip()]
    if not texts:
        raise SummaryImpossible("the transcript has no text")
    budget_tokens = chat_model.context_tokens - MAX_OUTPUT_TOKENS - PROMPT_ALLOWANCE_TOKENS

    async def complete(messages: list[ChatMessage]) -> str:
        return await chat_model.complete(messages, max_output_tokens=MAX_OUTPUT_TOKENS)

    parts = split_into_parts(texts, budget_tokens)
    if len(parts) == 1:
        return await complete(summary_messages(title, language, "\n".join(parts[0])))

    notes = [
        await complete(part_notes_messages(title, language, "\n".join(part), number, len(parts)))
        for number, part in enumerate(parts, start=1)
    ]
    while len(groups := split_into_parts(notes, budget_tokens)) > 1:
        if len(groups) == len(notes):
            raise SummaryImpossible("the model's context is too small to combine notes")
        notes = [
            await complete(combined_notes_messages(title, language, group)) for group in groups
        ]
    return await complete(summary_from_notes_messages(title, language, notes))


def split_into_parts(texts: Sequence[str], budget_tokens: int) -> list[list[str]]:
    """Group consecutive texts, in order, into as few parts as fit the budget each.

    Each text is costed as it appears in the prompt, JSON-escaped and quoted. For
    a transcript part the quotes also cover the line breaks that join its texts;
    for notes, sent as a JSON list, the separators between items fall within
    PROMPT_ALLOWANCE_TOKENS.

    Raises:
        SummaryImpossible: one text alone does not fit.
    """
    parts: list[list[str]] = []
    part: list[str] = []
    part_tokens = 0
    for text in texts:
        tokens = estimate_tokens(json.dumps(text, ensure_ascii=False))
        if tokens > budget_tokens:
            raise SummaryImpossible(
                f"a piece of {tokens} estimated tokens does not fit the {budget_tokens} available"
            )
        if part and part_tokens + tokens > budget_tokens:
            parts.append(part)
            part, part_tokens = [], 0
        part.append(text)
        part_tokens += tokens
    parts.append(part)
    return parts


def estimate_tokens(text: str) -> int:
    wide = sum(1 for character in text if unicodedata.east_asian_width(character) in {"W", "F"})
    return wide + math.ceil((len(text) - wide) / NARROW_CHARACTERS_PER_TOKEN)
