"""WI-005 C1 and C2, and WI-007 C1 to C3: turning recognised text and timed tokens into timed segments.

WI-007's tests are named `test_wi007_…`, because both work items have a C1 and a C2.

Ported from Dongle's tests/unit/pipeline/test_sentences.py (sentence → segment,
seconds → integer milliseconds), with NT2W's checks on the order of the result
and on characters that must not be lost.
"""

import pytest

from nt2w.transcription.reconciliation import AlignmentError, TimedToken
from nt2w.transcription.segments import Segment, build_segments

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


# --- Timing (WI-005 C1) -----------------------------------------------------------


def test_c1_segment_time_spans_its_first_to_last_token_in_integer_milliseconds() -> None:
    """WI-005 C1: times are whole milliseconds taken from the tokens, never estimated."""
    first, second = build_segments("你好。再见。", make_tokens(list("你好再见")))

    assert (first.start_ms, first.end_ms) == (0, 400)
    assert (second.start_ms, second.end_ms) == (400, 800)


def test_c1_time_shared_around_a_symbol_stays_in_whole_milliseconds() -> None:
    """WI-005 C1: a segment boundary inside a token split at a symbol is still a whole millisecond."""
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
    """WI-005 C1 and AC-30: impossible times are an alignment error, so nothing wrong is saved."""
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


# --- No written character is lost (WI-005 C2) ------------------------------------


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
    """WI-005 C2: Dongle dropped these characters; NT2W keeps every written character."""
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
    """WI-005 C2: joined, the segments' texts are the recognised text, apart from whitespace between them."""
    segments = build_segments(text, make_tokens(units))

    assert without_whitespace("".join(segment.text for segment in segments)) == without_whitespace(
        text
    )


# --- The ASCII full stop (AC-28) ---------------------------------------------------


@pytest.mark.parametrize(
    ("text", "units", "expected"),
    [
        ("It works. Next one.", ["It", "works", "Next", "one"], ["It works.", "Next one."]),
        ("It works.\nNext.", ["It", "works", "Next"], ["It works.", "Next."]),
        (
            'He said "go." Then he left.',
            ["He", "said", "go", "Then", "he", "left"],
            ['He said "go."', "Then he left."],
        ),
        (
            "It was late (very late.) We left.",
            ["It", "was", "late", "very", "late", "We", "left"],
            ["It was late (very late.)", "We left."],
        ),
        ("It ends here.", ["It", "ends", "here"], ["It ends here."]),
    ],
    ids=["before-a-space", "before-a-newline", "before-a-quote", "before-a-bracket", "at-the-end"],
)
def test_ac28_a_full_stop_the_text_leaves_ends_a_segment(
    text: str, units: list[str], expected: list[str]
) -> None:
    """AC-28: before whitespace, closing punctuation or the end of the text."""
    assert segment_texts(text, units) == expected


@pytest.mark.parametrize(
    ("text", "units"),
    [
        (
            "It costs 3.5 dollars and 0.25 cents.",
            ["It", "costs", "35", "dollars", "and", "025", "cents"],
        ),
        ("Visit example.com today.", ["Visit", "examplecom", "today"]),
        ("Go to https://www.example.org/a.b now.", ["Go", "to", "httpswwwexampleorgab", "now"]),
        ("The U.S.A team won.", ["The", "USA", "team", "won"]),
        ("Apples, pears, etc., were sold.", ["Apples", "pears", "etc", "were", "sold"]),
        ("The U.S.'s policy changed.", ["The", "USs", "policy", "changed"]),
        ("Acme Inc.’s results improved.", ["Acme", "Incs", "results", "improved"]),
    ],
    ids=[
        "decimals",
        "domain",
        "url",
        "inner-dots-of-an-abbreviation",
        "before-a-comma",
        "before-an-apostrophe",
        "before-a-curly-apostrophe",
    ],
)
def test_ac28_a_full_stop_inside_a_word_or_before_a_comma_does_not_end_a_segment(
    text: str, units: list[str]
) -> None:
    """AC-28: the period in `3.5` does not end a segment, nor does one in an address."""
    assert segment_texts(text, units) == [text]


def test_ac28_an_abbreviation_before_a_space_ends_a_segment_early_as_accepted() -> None:
    """AC-28: spec §19.7 accepts this cut; search finds phrases across segments (FR-12)."""
    text = "Dr. Smith met the U.S.A. team."
    units = ["Dr", "Smith", "met", "the", "USA", "team"]

    assert segment_texts(text, units) == ["Dr.", "Smith met the U.S.A.", "team."]


def test_ac28_mixed_chinese_and_english_segments() -> None:
    """AC-28: Chinese endings, the English full stop and a decimal in one transcript."""
    text = "这是3.5版本。It works. 我用iPhone 拍的。OK."
    units = ["这", "是", "35", "版", "本", "It", "works", "我", "用", "iPhone", "拍", "的", "OK"]

    assert segment_texts(text, units) == [
        "这是3.5版本。",
        "It works.",
        "我用iPhone 拍的。",
        "OK.",
    ]


# --- ASCII quotes (WI-007 C3) ------------------------------------------------------


def test_wi007_c3_an_ascii_quote_after_whitespace_opens_the_next_segment() -> None:
    """WI-007 C3: the opening quote of `"Stop,"` belongs to the segment it starts."""
    text = "He left. \"Stop,\" she said. 'Why?' he asked."
    units = ["He", "left", "Stop", "she", "said", "Why", "he", "asked"]

    assert segment_texts(text, units) == [
        "He left.",
        '"Stop," she said.',
        "'Why?'",
        "he asked.",
    ]


# --- The maximum segment length (AC-28, WI-007 C1 and C2) -------------------------


def timed_words(words: list[str], step_ms: int) -> list[TimedToken]:
    """One token per word, each step_ms long, back to back from 0 ms."""
    return [TimedToken(word, i * step_ms, (i + 1) * step_ms) for i, word in enumerate(words)]


def test_ac28_a_long_segment_is_cut_at_the_comma_nearest_its_middle() -> None:
    """AC-28: 50 s with commas at 10 s and 30 s; the middle is at 25 s."""
    text = "one two, three four five six, (seven) eight nine ten."
    words = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]

    segments = build_segments(text, timed_words(words, 5_000), max_segment_ms=30_000)

    assert [segment.text for segment in segments] == [
        "one two, three four five six,",
        "(seven) eight nine ten.",
    ]
    assert [(s.start_ms, s.end_ms) for s in segments] == [(0, 30_000), (30_000, 50_000)]


def test_ac28_a_long_mandarin_segment_is_cut_at_the_chinese_comma() -> None:
    """AC-28: 2.6 s against a 2 s maximum; the comma ends at 1.4 s, nearest the middle."""
    text = "我们今天去公园，然后回家吃饭。"

    segments = build_segments(
        text, make_tokens(list("我们今天去公园然后回家吃饭")), max_segment_ms=2_000
    )

    assert [segment.text for segment in segments] == ["我们今天去公园，", "然后回家吃饭。"]
    assert [(s.start_ms, s.end_ms) for s in segments] == [(0, 1_400), (1_400, 2_600)]


def test_ac28_without_a_comma_a_long_segment_is_cut_at_the_largest_gap_between_tokens() -> None:
    """AC-28: the 2 s pause after "three" wins over the middle; times are the tokens' own."""
    tokens = [
        TimedToken("one", 0, 4_000),
        TimedToken("two", 4_000, 8_000),
        TimedToken("three", 8_000, 12_000),
        TimedToken("four", 14_000, 18_000),
        TimedToken("five", 18_000, 22_000),
        TimedToken("six", 22_000, 26_000),
        TimedToken("seven", 26_000, 30_000),
        TimedToken("eight", 30_000, 34_000),
    ]

    segments = build_segments(
        "one two three four five six seven eight.", tokens, max_segment_ms=30_000
    )

    assert [segment.text for segment in segments] == [
        "one two three",
        "four five six seven eight.",
    ]
    assert [(s.start_ms, s.end_ms) for s in segments] == [(0, 12_000), (14_000, 34_000)]


def test_ac28_of_equal_gaps_the_one_nearest_the_middle_is_cut() -> None:
    """AC-28: 40 s of back-to-back words; the middle falls after the fourth."""
    words = ["one", "two", "three", "four", "five", "six", "seven", "eight"]

    segments = build_segments(
        " ".join(words) + ".", timed_words(words, 5_000), max_segment_ms=30_000
    )

    assert [segment.text for segment in segments] == [
        "one two three four",
        "five six seven eight.",
    ]


def test_ac28_a_very_long_segment_is_cut_again_until_no_part_is_over_the_maximum() -> None:
    """AC-28: ten minutes of speech without punctuation, cut at real token boundaries only."""
    words = [f"word{i}" for i in range(300)]
    tokens = timed_words(words, 2_000)
    text = " ".join(words)

    segments = build_segments(text, tokens, max_segment_ms=30_000)

    assert all(segment.end_ms - segment.start_ms <= 30_000 for segment in segments)
    assert " ".join(segment.text for segment in segments) == text
    assert [token for segment in segments for token in segment.tokens] == tokens


def test_ac28_a_segment_exactly_at_the_maximum_is_not_cut() -> None:
    segments = build_segments(
        "one, two, three.", timed_words(["one", "two", "three"], 10_000), max_segment_ms=30_000
    )

    assert [segment.text for segment in segments] == ["one, two, three."]


def test_ac28_the_default_maximum_is_30_seconds() -> None:
    """AC-28: spec §19.7 proposes 30 s; OD-17 confirmed it. 30 s stays whole, 30.001 s is cut."""
    at_the_maximum = timed_words(["one", "two", "three"], 10_000)
    just_over = at_the_maximum[:2] + [TimedToken("three", 20_000, 30_001)]

    assert len(build_segments("one two three.", at_the_maximum)) == 1
    assert len(build_segments("one two three.", just_over)) == 2


def test_wi007_c1_a_symbol_written_after_a_word_stays_with_it_at_a_cut() -> None:
    """WI-007 C1: `35℃` is one written word; the cut after it leaves the ℃ in the first part."""
    words = ["It", "is", "35", "today", "and", "very", "hot"]
    tokens = timed_words(words, 5_000)

    segments = build_segments("It is 35℃ today and very hot.", tokens, max_segment_ms=30_000)

    assert [segment.text for segment in segments] == ["It is 35℃", "today and very hot."]


@pytest.mark.parametrize(
    ("text", "word"),
    [("a 3.5", "35"), ("a 1,000", "1000"), ("a COVID-19", "COVID19"), ("a it’s", "its")],
    ids=["decimal", "thousands-comma", "hyphen", "curly-apostrophe"],
)
def test_wi007_c1_a_long_segment_is_never_cut_inside_a_written_word(text: str, word: str) -> None:
    """WI-007 C1: the cut inside the word would be nearer the middle (and after a comma, in `1,000`),
    but it would split one written word, so the cut goes between words."""
    tokens = [TimedToken("a", 0, 1_000), TimedToken(word, 1_000, 21_000)]

    segments = build_segments(text, tokens, max_segment_ms=15_000)

    assert [segment.text for segment in segments] == ["a", text.removeprefix("a ")]


def test_wi007_c1_a_single_word_longer_than_the_maximum_is_kept_whole() -> None:
    """WI-007 C1: cutting it would need a time no token gives."""
    (segment,) = build_segments("Hello.", [TimedToken("Hello", 0, 40_000)], max_segment_ms=30_000)

    assert (segment.start_ms, segment.end_ms) == (0, 40_000)


def test_wi007_c2_cutting_a_long_segment_loses_no_written_character() -> None:
    """WI-007 C2: punctuation, brackets and quotes all survive the cuts, in order."""
    text = '“Well,” he said (slowly), "we — I mean you — should go; now, 3.5 km away."'
    units = ["Well", "he", "said", "slowly", "we", "I", "mean", "you", "should", "go", "now"]
    units += ["35", "km", "away"]

    segments = build_segments(text, make_tokens(units), max_segment_ms=600)

    assert len(segments) > 1
    assert all(segment.end_ms - segment.start_ms <= 600 for segment in segments)
    assert without_whitespace("".join(s.text for s in segments)) == without_whitespace(text)
