"""Walk the recogniser's punctuated text and the forced aligner's timed tokens together.

The aligner times only what is spoken, letters and digits; punctuation, spaces
and symbols are left out, even inside a word ("COVID-19" is timed as one token
"COVID19"). Reconciling puts each token in its place in the text, keeps every
unspoken character as plain text, and fails closed when the two do not match
(spec §19.6, steps 1 and 2).
"""

import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import groupby


@dataclass(frozen=True)
class TimedToken:
    """A stretch of spoken text and when it is spoken, in milliseconds from the start of the audio.

    Mandarin is timed per character, English per word.
    """

    text: str
    start_ms: int
    end_ms: int


type Piece = TimedToken | str
"""A timed token, or one unspoken character of the text."""


class AlignmentError(Exception):
    """The recognised text and its timed tokens do not match, so no timing can be trusted."""


def is_spoken(char: str) -> bool:
    """Whether a character is timed by the aligner: letters and digits, not punctuation, spaces or symbols."""
    return unicodedata.category(char)[0] in "LN"


def reconcile(text: str, tokens: Sequence[TimedToken]) -> Iterator[Piece]:
    """Yield the text in order: timed tokens for speech, single characters for everything unspoken.

    Each token covers the next spoken characters of the text, as many as it has,
    compared without regard to case; the token yielded takes the text's spelling.
    A token that spans a symbol is split around it.

    Raises:
        AlignmentError: tokens are left over, the text has speech no token covers,
            or a token's characters differ from the text's. The message gives
            positions, never transcript text, so that it can be logged (spec §17.8).
    """
    position = 0
    for index, token in enumerate(tokens):
        spoken = [char for char in token.text if is_spoken(char)]
        if not spoken:
            continue
        while position < len(text) and not is_spoken(text[position]):
            yield text[position]
            position += 1
        if position == len(text):
            raise AlignmentError(
                f"{len(tokens) - index} of {len(tokens)} tokens left over after the text ended"
            )
        end = _end_of_span(text, position, spoken, index)
        yield from _split_at_unspoken(token, text[position:end])
        position = end

    if any(is_spoken(char) for char in text[position:]):
        raise AlignmentError(f"Text has more speech than tokens from character {position}")
    yield from text[position:]


def _end_of_span(text: str, start: int, spoken: list[str], token_index: int) -> int:
    """Where the stretch of text from start that holds the token's spoken characters ends."""
    position = start
    for char in spoken:
        while position < len(text) and not is_spoken(text[position]):
            position += 1
        if position == len(text) or text[position].casefold() != char.casefold():
            raise AlignmentError(
                f"Token {token_index} does not match the text at character {position}"
            )
        position += 1
    return position


def _split_at_unspoken(token: TimedToken, span: str) -> Iterator[Piece]:
    """Yield the token's stretch of text as pieces, sharing its time among the spoken parts.

    This is the only interpolation in the pipeline (FR-09): each part's share is
    in proportion to its length, in whole milliseconds, inside the token's own
    start and end.
    """
    spoken_total = sum(map(is_spoken, span))
    duration_ms = token.end_ms - token.start_ms
    spoken_so_far = 0
    for is_speech, run in groupby(span, key=is_spoken):
        part = "".join(run)
        if not is_speech:
            yield from part
            continue
        start_ms = token.start_ms + round(duration_ms * spoken_so_far / spoken_total)
        spoken_so_far += len(part)
        end_ms = token.start_ms + round(duration_ms * spoken_so_far / spoken_total)
        yield TimedToken(part, start_ms, end_ms)
