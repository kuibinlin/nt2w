"""Join pieces of transcript text so that English words stay apart and Mandarin stays unspaced.

One rule, used wherever two pieces meet: chunk texts before segments are built
(spec §19.7), and later segments for the readable transcript (FR-10) and for
search (FR-12). Not yet run on real audio (OD-17; validated in M3 slice 7).
"""

import unicodedata
from collections.abc import Iterable

# Chinese double quotes, ellipsis and dash are the same characters as in English,
# not drawn full width, so their width does not mark them as CJK. Single curly
# quotes are left out: English writes its apostrophe with one (`it’s`). Not yet
# run on real audio (OD-17).
CHINESE_SHARED_PUNCTUATION = frozenset("“”…—")


def join_texts(texts: Iterable[str]) -> str:
    """Join texts in order, with one space between two unless both sides are Han or CJK punctuation.

    No space is added where one is already there, and empty texts (from silent
    chunks) add nothing. A boundary between Mandarin and English gets a space,
    so that an English full stop before Mandarin is still followed by whitespace
    and ends its segment.
    """
    joined, _ = join_with_offsets(texts)
    return joined


def join_with_offsets(texts: Iterable[str]) -> tuple[str, list[int]]:
    """`join_texts`, and where each text starts in the joined text, in code points.

    Search uses the offsets to tell which segments a match in the joined text
    touches (FR-12). An empty text starts where the text before it ends.
    """
    pieces: list[str] = []
    length = 0
    starts: list[int] = []
    for text in texts:
        if text and pieces and _needs_space(pieces[-1][-1], text[0]):
            pieces.append(" ")
            length += 1
        starts.append(length)
        if text:
            pieces.append(text)
            length += len(text)
    return "".join(pieces), starts


def _needs_space(before: str, after: str) -> bool:
    if before.isspace() or after.isspace():
        return False
    return not (is_cjk(before) and is_cjk(after))


def is_cjk(char: str) -> bool:
    """Whether a character is a Han character or CJK punctuation: written with no spaces around it.

    CJK punctuation is punctuation drawn full width (`。，、「」（）！？`) and the
    Chinese marks Unicode shares with English (`CHINESE_SHARED_PUNCTUATION`). Kana
    and Hangul are not included: Korean puts spaces between words.
    """
    is_han = unicodedata.name(char, "").startswith(
        ("CJK UNIFIED IDEOGRAPH", "CJK COMPATIBILITY IDEOGRAPH")
    )
    is_full_width_punctuation = unicodedata.category(char).startswith(
        "P"
    ) and unicodedata.east_asian_width(char) in {"W", "F"}
    return is_han or is_full_width_punctuation or char in CHINESE_SHARED_PUNCTUATION
