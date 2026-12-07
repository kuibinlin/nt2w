"""Turning recognised text and timed tokens into timed segments.

Ported from Dongle's tests/unit/pipeline/test_sentences.py (sentence → segment,
seconds → integer milliseconds), with N2Watch's checks on the order of the result
and on characters that must not be lost.
"""

import pytest

from n2watch.transcription.reconciliation import AlignmentError, TimedToken
from n2watch.transcription.segments import Segment, build_segments

STEP_MS = 200  # length of each token in the test data


def make_tokens(units: list[str]) -> list[TimedToken]:
    """One token per unit, each STEP_MS long, back to back from 0 ms."""
    return [TimedToken(unit, i * STEP_MS, (i + 1) * STEP_MS) for i, unit in enumerate(units)]


def segment_texts(text: str, units: list[str]) -> list[str]:
    return [segment.text for segment in build_segments(text, make_tokens(units))]


def without_whitespace(text: str) -> str:
    return "".join(text.split())


# --- Splitting into segments ---------------------------------------------------


def test_splits_at_sentence_ending_marks() -> None:
    assert segment_texts("你好，我是美玲。你呢？", list("你好我是美玲你呢")) == [
        "你好，我是美玲。",
        "你呢？",
    ]


def test_commas_do_not_end_a_segment() -> None:
    assert segment_texts("同样的税务减免，因为收入不同。", list("同样的税务减免因为收入不同")) == [
        "同样的税务减免，因为收入不同。"
    ]


def test_ascii_question_and_exclamation_marks_end_a_segment() -> None:
    assert segment_texts("Really? Yes!", ["Really", "Yes"]) == ["Really?", "Yes!"]


def test_text_without_a_final_ending_mark_becomes_the_last_segment() -> None:
    assert segment_texts("你好。同样一年", list("你好同样一年")) == ["你好。", "同样一年"]


def test_closing_quote_stays_with_the_segment_it_closes() -> None:
    assert segment_texts("他说：“好。”然后走了。", list("他说好然后走了")) == [
        "他说：“好。”",
        "然后走了。",
    ]


def test_opening_quote_starts_the_next_segment() -> None:
    assert segment_texts("你好。“再见。”", list("你好再见")) == ["你好。", "“再见。”"]


def test_a_symbol_starting_a_segment_stays_with_it() -> None:
    assert segment_texts("好。$5。", ["好", "5"]) == ["好。", "$5。"]


def test_whitespace_between_segments_is_dropped() -> None:
    assert segment_texts("Hi!  Bye!", ["Hi", "Bye"]) == ["Hi!", "Bye!"]


def test_an_ending_mark_inside_a_token_still_ends_the_segment() -> None:
    # The aligner joins digits across punctuation: "3。4" is timed as one token "34".
    segments = build_segments(
        "等了3。4个人来了。", make_tokens(["等", "了", "34", "个", "人", "来", "了"])
    )

    assert [segment.text for segment in segments] == ["等了3。", "4个人来了。"]
    assert segments[0].end_ms == segments[1].start_ms


def test_multi_character_tokens_such_as_english_words_in_mandarin() -> None:
    (segment,) = build_segments(
        "我用iPhone 拍的。", make_tokens(["我", "用", "iPhone", "拍", "的"])
    )

    assert segment.text == "我用iPhone 拍的。"
    assert [token.text for token in segment.tokens] == ["我", "用", "iPhone", "拍", "的"]


@pytest.mark.parametrize("text", ["", "   ", "\n"])
def test_text_without_speech_gives_no_segments(text: str) -> None:
    assert build_segments(text, []) == []


# --- Timing ----------------------------------------------------------------------


def test_c1_segment_time_spans_its_first_to_last_token_in_integer_milliseconds() -> None:
    """C1: times are whole milliseconds taken from the tokens, never estimated."""
    first, second = build_segments("你好。再见。", make_tokens(list("你好再见")))

    assert (first.start_ms, first.end_ms) == (0, 400)
    assert (second.start_ms, second.end_ms) == (400, 800)


def test_c1_time_shared_around_a_symbol_stays_in_whole_milliseconds() -> None:
    """C1: a segment boundary inside a token split at a symbol is still a whole millisecond."""
    tokens = [TimedToken("等", 0, 200), TimedToken("34", 200, 501), TimedToken("个", 501, 700)]

    first, second = build_segments("等3。4个。", tokens)

    times = [ms for s in (first, second) for t in s.tokens for ms in (t.start_ms, t.end_ms)]
    assert all(type(ms) is int for ms in times + [first.end_ms, second.start_ms])
    assert first.end_ms == second.start_ms == 350


def test_segment_keeps_the_timing_of_each_token() -> None:
    (segment,) = build_segments("你好。", make_tokens(list("你好")))

    assert segment == Segment(
        text="你好。",
        start_ms=0,
        end_ms=400,
        tokens=(TimedToken("你", 0, 200), TimedToken("好", 200, 400)),
    )


@pytest.mark.parametrize(
    ("text", "tokens", "message"),
    [
        ("你好。", [TimedToken("你", -5, 200), TimedToken("好", 200, 400)], "before the audio"),
        ("好。", [TimedToken("好", 400, 300)], "ends before it starts"),
        (
            "你好。再见。",
            [TimedToken("你", 500, 600), TimedToken("好", 600, 700)]
            + [TimedToken("再", 100, 200), TimedToken("见", 200, 300)],
            "starts before the previous segment",
        ),
    ],
    ids=["negative-start", "end-before-start", "start-goes-backwards"],
)
def test_c1_timings_out_of_order_raise_alignment_error(
    text: str, tokens: list[TimedToken], message: str
) -> None:
    """C1 and AC-30: impossible times are an alignment error, so nothing wrong is saved."""
    with pytest.raises(AlignmentError, match=message):
        build_segments(text, tokens)


# --- Symbols the forced aligner leaves out (AC-25) -------------------------------


@pytest.mark.parametrize(
    ("text", "units"),
    [
        ("说COVID-19。", ["说", "COVID19"]),
        ("今天35℃。", ["今", "天", "35"]),
        ("今天35℃，1+1=2。", ["今", "天", "35", "11", "2"]),
        ("It costs 3.5 dollars.", ["It", "costs", "35", "dollars"]),
        ("我用iPhone 拍的。", ["我", "用", "iphone", "拍", "的"]),
    ],
    ids=["covid-19", "35-degrees", "1+1=2", "3.5", "mixed-language"],
)
def test_ac25_symbols_inside_or_between_words_keep_the_text_exactly(
    text: str, units: list[str]
) -> None:
    """AC-25: alignment succeeds and the segment text is the recognised text, unchanged."""
    segments = build_segments(text, make_tokens(units))

    assert [segment.text for segment in segments] == [text]


def test_ac25_symbols_between_tokens_are_kept_as_text() -> None:
    """AC-25: `1+1=2` timed as "11", "2" keeps its symbols; the digits become their own tokens."""
    (segment,) = build_segments("今天35℃，1+1=2。", make_tokens(["今", "天", "35", "11", "2"]))

    assert [token.text for token in segment.tokens] == ["今", "天", "35", "1", "1", "2"]


# --- No written character is lost (C2) -------------------------------------------


@pytest.mark.parametrize(
    ("text", "units", "expected"),
    [
        ("……你好。", ["你", "好"], ["……你好。"]),
        ("，你好。", ["你", "好"], ["，你好。"]),
        ("你好。“", ["你", "好"], ["你好。“"]),
        ("你好。再见。（", ["你", "好", "再", "见"], ["你好。", "再见。（"]),
        ("Hi! ( yes )", ["Hi", "yes"], ["Hi!", "( yes )"]),
        ("你好。（）再见。", ["你", "好", "再", "见"], ["你好。", "（）再见。"]),
        ("你好。（）", ["你", "好"], ["你好。（）"]),
    ],
    ids=[
        "leading-ellipsis",
        "leading-comma",
        "trailing-opening-quote",
        "trailing-opening-bracket",
        "space-after-an-opening-bracket",
        "brackets-between-segments",
        "brackets-after-the-last-segment",
    ],
)
def test_c2_punctuation_and_spaces_dongle_dropped_are_kept(
    text: str, units: list[str], expected: list[str]
) -> None:
    """C2: Dongle dropped these characters; N2Watch keeps every written character."""
    assert segment_texts(text, units) == expected


@pytest.mark.parametrize(
    ("text", "units"),
    [
        ("他说：“好。”然后走了。", list("他说好然后走了")),
        ("“你好！”——他说。……", list("你好他说")),
        ("Really? (Yes.) $5!", ["Really", "Yes", "5"]),
    ],
)
def test_c2_segments_hold_every_non_space_character_of_the_text(
    text: str, units: list[str]
) -> None:
    """C2: joined, the segments' texts are the recognised text, apart from whitespace between them."""
    segments = build_segments(text, make_tokens(units))

    assert without_whitespace("".join(segment.text for segment in segments)) == without_whitespace(
        text
    )
