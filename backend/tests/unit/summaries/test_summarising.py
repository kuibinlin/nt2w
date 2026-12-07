"""WI-012 C2, C3, C4: one summary from a transcript of any length, through a fake chat model."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest

from n2watch.summaries.chat_model import ChatMessage, ChatModelUnavailable
from n2watch.summaries.prompts import PROMPT_REVISION
from n2watch.summaries.summarising import (
    MAX_OUTPUT_TOKENS,
    PROMPT_ALLOWANCE_TOKENS,
    SummaryImpossible,
    configuration_key,
    estimate_tokens,
    split_into_parts,
    summarise,
)


@dataclass
class FakeChatModel:
    """Answers each kind of prompt with a short, recognisable reply and records what it was sent."""

    name: str = "fake-model:1b"
    context_tokens: int = 8192
    reply_words: int = 5
    prompts: list[dict[str, Any]] = field(default_factory=list)

    async def complete(self, messages: Sequence[ChatMessage], *, max_output_tokens: int) -> str:
        assert max_output_tokens == MAX_OUTPUT_TOKENS
        data = json.loads(messages[1].content)
        self.prompts.append(data)
        filler = " word" * self.reply_words
        if "transcript_part" in data:
            return f"notes on part {data['transcript_part']['number']}{filler}"
        if "Merge them" in messages[0].content:
            return f"combined {len(data['notes_on_consecutive_parts'])} notes{filler}"
        return "the summary"


def summary_of(model: FakeChatModel, segment_texts: Sequence[str], language: str = "en") -> str:
    return asyncio.run(summarise(model, "A title", language, segment_texts))


def budget(model: FakeChatModel) -> int:
    return model.context_tokens - MAX_OUTPUT_TOKENS - PROMPT_ALLOWANCE_TOKENS


def test_c3_a_transcript_that_fits_is_summarised_in_one_reply() -> None:
    model = FakeChatModel()

    summary = summary_of(model, ["First sentence.", "  ", "Second sentence."])

    assert summary == "the summary"
    assert model.prompts == [
        {"title": "A title", "transcript": "First sentence.\nSecond sentence."}
    ]


def test_c3_a_long_transcript_is_split_at_segments_and_summarised_from_notes() -> None:
    model = FakeChatModel()
    segments = [f"Sentence number {index} is about the weather." for index in range(3000)]

    summary = summary_of(model, segments)

    assert summary == "the summary"
    *part_prompts, final = model.prompts
    parts = [prompt["transcript_part"] for prompt in part_prompts]
    assert len(parts) > 1
    assert [part["number"] for part in parts] == list(range(1, len(parts) + 1))
    assert {part["of"] for part in parts} == {len(parts)}
    # Every segment once, whole and in order; each part within the budget.
    assert "\n".join(part["text"] for part in parts).split("\n") == segments
    for part in parts:
        assert estimate_tokens(json.dumps(part["text"], ensure_ascii=False)) <= budget(model)
    assert final == {
        "title": "A title",
        "notes_on_consecutive_parts": [
            f"notes on part {number} word word word word word"
            for number in range(1, len(parts) + 1)
        ],
    }


def test_c3_notes_that_do_not_fit_together_are_combined_until_they_do() -> None:
    model = FakeChatModel(reply_words=600)
    segments = [f"Sentence number {index} is about the weather." for index in range(6000)]

    summary = summary_of(model, segments)

    assert summary == "the summary"
    combining = [prompt for prompt in model.prompts[:-1] if "notes_on_consecutive_parts" in prompt]
    assert combining, "the notes should not all fit one prompt"
    final_notes = model.prompts[-1]["notes_on_consecutive_parts"]
    assert isinstance(final_notes, list)
    assert all(note.startswith("combined ") for note in final_notes)


def test_c3_a_context_too_small_to_combine_notes_is_an_error_not_a_loop() -> None:
    # Each note alone takes most of the budget, so no two fit together.
    model = FakeChatModel(reply_words=3500)
    segments = [f"Sentence number {index} is about the weather." for index in range(3000)]

    with pytest.raises(SummaryImpossible, match="too small"):
        summary_of(model, segments)


def test_c3_a_segment_longer_than_the_context_is_an_error_not_a_cut() -> None:
    model = FakeChatModel()

    with pytest.raises(SummaryImpossible, match="does not fit"):
        summary_of(model, ["Short.", "word " * 20_000])

    assert model.prompts == []


def test_c3_splitting_keeps_order_and_fills_each_part() -> None:
    texts = ["aaaaaaa", "bbbbbbb", "ccccccc", "ddddddd"]  # 3 estimated tokens each, quoted

    assert split_into_parts(texts, 6) == [["aaaaaaa", "bbbbbbb"], ["ccccccc", "ddddddd"]]
    assert split_into_parts(texts, 5) == [["aaaaaaa"], ["bbbbbbb"], ["ccccccc"], ["ddddddd"]]


def test_c3_tokens_are_estimated_high_and_han_characters_count_one_each() -> None:
    assert estimate_tokens("") == 0
    assert estimate_tokens("Singapore") == 3
    assert estimate_tokens("新加坡") == 3
    assert estimate_tokens("新加坡 AI") == 4


@pytest.mark.parametrize("segments", [[], ["", "   ", "\n"]])
def test_c3_a_transcript_without_text_is_not_summarised(segments: list[str]) -> None:
    model = FakeChatModel()

    with pytest.raises(SummaryImpossible, match="no text"):
        summary_of(model, segments)

    assert model.prompts == []


@pytest.mark.parametrize("language", ["ja", "", "EN", "unknown"])
def test_c4_a_language_with_no_summary_is_refused(language: str) -> None:
    model = FakeChatModel()

    with pytest.raises(SummaryImpossible, match="language"):
        summary_of(model, ["Text."], language=language)

    assert model.prompts == []


def test_c3_a_model_error_reaches_the_caller() -> None:
    class UnavailableModel(FakeChatModel):
        async def complete(self, messages: Sequence[ChatMessage], *, max_output_tokens: int) -> str:
            raise ChatModelUnavailable("the model server did not answer")

    with pytest.raises(ChatModelUnavailable):
        summary_of(UnavailableModel(), ["Text."])


def test_c2_the_configuration_key_names_the_model_prompt_context_and_transcript() -> None:
    model = FakeChatModel(name="example:7b-q4", context_tokens=16_384)
    texts = ["It rained.", "The reservoirs are full."]

    key = configuration_key(model, texts)

    assert key.startswith(f"model=example:7b-q4;prompt={PROMPT_REVISION};context=16384;transcript=")
    assert key == configuration_key(model, list(texts))
    other_model = FakeChatModel(name="example:7b-q8", context_tokens=16_384)
    assert key != configuration_key(other_model, texts)
    smaller_context = FakeChatModel(name="example:7b-q4", context_tokens=8192)
    assert key != configuration_key(smaller_context, texts)
    assert key != configuration_key(model, ["It rained.", "The reservoirs are empty."])
    # Segments are told apart, not just their joined text.
    assert key != configuration_key(model, ["It rained. The reservoirs are full."])
