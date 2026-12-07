"""Joining pieces of transcript text: English words keep a space, Mandarin gets none (spec §19.7)."""

import pytest

from n2watch.transcription.joining import is_cjk, join_texts, join_with_offsets


@pytest.mark.parametrize(
    ("texts", "joined"),
    [
        (["Hello world.", "Next one."], "Hello world. Next one."),
        (["and the", "next thing"], "and the next thing"),
        (["It costs 3", "dollars"], "It costs 3 dollars"),
    ],
    ids=["after-a-full-stop", "between-two-words", "after-a-digit"],
)
def test_ac27_english_words_either_side_of_a_boundary_are_not_glued(
    texts: list[str], joined: str
) -> None:
    """AC-27: Dongle joined `world.` and `Next` as `world.Next`."""
    assert join_texts(texts) == joined


@pytest.mark.parametrize(
    ("texts", "joined"),
    [
        (["我们今天", "去公园"], "我们今天去公园"),
        (["你好。", "再见"], "你好。再见"),
        (["你好", "，再见"], "你好，再见"),
        (["他说：「好", "」然后"], "他说：「好」然后"),
        (["数字𠀀", "豈"], "数字𠀀豈"),
        (["他说：“你好。”", "我们走吧。"], "他说：“你好。”我们走吧。"),
        (["他说", "“你好”"], "他说“你好”"),
        (["等等……", "好吧——走"], "等等……好吧——走"),
    ],
    ids=[
        "han-and-han",
        "cjk-full-stop-and-han",
        "han-and-cjk-comma",
        "corner-brackets",
        "extension-and-compatibility-ideographs",
        "closing-chinese-quote",
        "opening-chinese-quote",
        "chinese-ellipsis-and-dash",
    ],
)
def test_ac27_no_space_is_inserted_between_han_characters(texts: list[str], joined: str) -> None:
    """AC-27: Mandarin is written without spaces; none is added at a boundary."""
    assert join_texts(texts) == joined


@pytest.mark.parametrize(
    ("texts", "joined"),
    [
        (["我用", "iPhone"], "我用 iPhone"),
        (["It was good.", "我们走了。"], "It was good. 我们走了。"),
        (["我们走了。", "Then"], "我们走了。 Then"),
    ],
    ids=["han-then-latin", "english-full-stop-then-han", "cjk-full-stop-then-latin"],
)
def test_ac27_a_boundary_between_mandarin_and_english_gets_a_space(
    texts: list[str], joined: str
) -> None:
    """AC-27: only Mandarin on both sides goes without a space, so an English full stop still ends its segment."""
    assert join_texts(texts) == joined


@pytest.mark.parametrize(
    "texts",
    [["Hello ", "world"], ["Hello", " world"], ["Hello\n", "world"]],
    ids=["space-before", "space-after", "newline-before"],
)
def test_a_space_already_at_the_boundary_is_not_doubled(texts: list[str]) -> None:
    assert join_texts(texts).split() == ["Hello", "world"]
    assert "  " not in join_texts(texts)


def test_empty_texts_from_silent_chunks_add_nothing() -> None:
    assert join_texts(["Hello", "", "world", ""]) == "Hello world"
    assert join_texts(["", ""]) == ""
    assert join_texts([]) == ""


@pytest.mark.parametrize(
    "texts",
    [
        ["Hello world.", "Next one."],
        ["我们今天", "去公园"],
        ["我用", "iPhone", "，好吗"],
        ["Hello ", "world"],
        ["", "Hello", "", "world", ""],
        [],
    ],
    ids=["english", "mandarin", "mixed", "space-already-there", "empty-texts", "nothing"],
)
def test_the_offsets_say_where_each_text_starts_in_the_joined_text(texts: list[str]) -> None:
    """Search maps a match back to its segments with these (FR-12, AC-14)."""
    joined, starts = join_with_offsets(texts)

    assert joined == join_texts(texts)
    assert len(starts) == len(texts)
    for text, start in zip(texts, starts, strict=True):
        assert joined[start : start + len(text)] == text


def test_an_empty_text_starts_where_the_text_before_it_ends() -> None:
    assert join_with_offsets(["Hello", "", "world"]) == ("Hello world", [0, 5, 6])


@pytest.mark.parametrize(
    ("char", "expected"),
    [
        ("中", True),
        ("。", True),
        ("，", True),
        ("「", True),
        ("（", True),
        ("“", True),
        ("”", True),
        ("…", True),
        ("—", True),
        ("a", False),
        (".", False),
        ("'", False),
        ("’", False),
        ("ア", False),
        ("한", False),
    ],
)
def test_cjk_means_han_characters_and_chinese_punctuation(char: str, expected: bool) -> None:
    """Chinese quotes, ellipsis and dash count, though not drawn full width; the apostrophe does
    not, since English words hold it (`it’s`). Kana and Hangul are not Han: Korean puts spaces
    between words."""
    assert is_cjk(char) is expected
