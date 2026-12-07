"""Walking the recognised text and the timed tokens together.

Ported from the alignment tests in Dongle's tests/unit/pipeline/test_sentences.py,
with times in integer milliseconds. Qwen3's forced aligner times only letters and
digits: "COVID-19" comes back as one token "COVID19", "35℃" as "35".
"""

import pytest

from n2watch.transcription.reconciliation import AlignmentError, TimedToken, reconcile


def test_punctuation_is_kept_in_place_between_tokens() -> None:
    tokens = [TimedToken("你", 0, 200), TimedToken("好", 200, 400)]

    assert list(reconcile("你，好。", tokens)) == [tokens[0], "，", tokens[1], "。"]


def test_ac25_a_symbol_inside_a_token_splits_it_and_shares_its_time() -> None:
    """AC-25: the token's time is shared by length, inside its own start and end."""
    tokens = [TimedToken("说", 0, 200), TimedToken("COVID19", 200, 900)]

    assert list(reconcile("说COVID-19。", tokens)) == [
        tokens[0],
        TimedToken("COVID", 200, 700),
        "-",
        TimedToken("19", 700, 900),
        "。",
    ]


def test_ac25_time_shared_around_a_symbol_is_whole_milliseconds_inside_the_token() -> None:
    """AC-25: three parts of a 100 ms token get whole milliseconds and keep the token's bounds."""
    pieces = list(reconcile("a-b-c", [TimedToken("abc", 1_000, 1_100)]))

    timed = [piece for piece in pieces if isinstance(piece, TimedToken)]
    assert [(t.start_ms, t.end_ms) for t in timed] == [
        (1_000, 1_033),
        (1_033, 1_067),
        (1_067, 1_100),
    ]


def test_token_letters_match_the_text_whatever_their_case_and_take_its_spelling() -> None:
    tokens = [TimedToken("用", 0, 200), TimedToken("iphone", 200, 600)]

    assert list(reconcile("用iPhone。", tokens)) == [
        tokens[0],
        TimedToken("iPhone", 200, 600),
        "。",
    ]


def test_tokens_with_nothing_spoken_are_skipped() -> None:
    tokens = [TimedToken("你", 0, 200), TimedToken("，", 200, 300), TimedToken("好", 300, 400)]

    assert list(reconcile("你，好", tokens)) == [tokens[0], "，", tokens[2]]


@pytest.mark.parametrize(
    ("text", "units", "message"),
    [
        ("你好吗。", ["你", "好"], "more speech than tokens"),
        ("你好。", ["你", "好", "吗"], "left over"),
        ("你好。", ["你", "们"], "does not match"),
        ("COVID-19。", ["COVID18"], "does not match"),
        ("你好。", [], "more speech than tokens"),
    ],
    ids=["missing-token", "extra-token", "different-character", "different-digit", "no-tokens"],
)
def test_ac30_tokens_that_do_not_match_the_text_raise_alignment_error(
    text: str, units: list[str], message: str
) -> None:
    """AC-30: a mismatch is an error, never a guess."""
    tokens = [TimedToken(unit, index * 200, (index + 1) * 200) for index, unit in enumerate(units)]

    with pytest.raises(AlignmentError, match=message):
        list(reconcile(text, tokens))


@pytest.mark.parametrize(
    ("text", "units"),
    [("秘密的话吗。", ["秘", "密"]), ("秘密。", ["秘", "密", "话"]), ("秘密。", ["秘", "话"])],
    ids=["missing-token", "extra-token", "different-character"],
)
def test_ac30_the_error_gives_positions_not_transcript_text(text: str, units: list[str]) -> None:
    """AC-30: the error is recorded, so it must not carry transcript text into logs (spec §17.8)."""
    tokens = [TimedToken(unit, index * 200, (index + 1) * 200) for index, unit in enumerate(units)]

    with pytest.raises(AlignmentError) as raised:
        list(reconcile(text, tokens))

    assert not set("秘密的话吗") & set(str(raised.value))
