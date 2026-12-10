"""Group reconciled text into timed, sentence-like segments: the canonical transcript (FR-10).

A segment runs to a sentence-ending mark, starts at its first token's start and
ends at its last token's end (spec §19.6, steps 3 and 4). One that runs longer
than the maximum is cut between words (spec §19.7). Times are never estimated:
they come from the tokens.
"""

import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import pairwise

from nt2w.transcription.joining import is_cjk
from nt2w.transcription.reconciliation import AlignmentError, Piece, TimedToken, reconcile

# Chinese endings and the ASCII question and exclamation marks always end a segment.
SEGMENT_ENDINGS = frozenset("。？！?!")

# The ASCII full stop ends a segment only where the text leaves it: before
# whitespace or the end, perhaps after closing punctuation. So "3.5",
# "example.com", "U.S.'s" and the inner dots of "U.S.A." do not, and "Dr. Smith"
# is cut early, which search tolerates (FR-12). Not yet validated on real English
# audio (OD-17).
FULL_STOP = "."

# ASCII quotes have no opening or closing form: after whitespace one opens what
# follows; elsewhere it closes what came before.
ASCII_QUOTES = frozenset("\"'")

# A segment longer than this is cut (spec §19.7). The worker passes its own
# setting, `transcription_max_segment_seconds`, whose default is also 30 s.
# Not yet validated on real audio (OD-17).
DEFAULT_MAX_SEGMENT_MS = 30_000

# A long segment is cut after one of these if it has one. Not yet validated on real
# audio (OD-17).
COMMAS = frozenset(",，")


@dataclass(frozen=True)
class Segment:
    """A sentence-like stretch of the transcript, its time range and the timed tokens inside it."""

    text: str
    start_ms: int
    end_ms: int
    tokens: tuple[TimedToken, ...]


def build_segments(
    text: str, tokens: Sequence[TimedToken], *, max_segment_ms: int = DEFAULT_MAX_SEGMENT_MS
) -> list[Segment]:
    """Split recognised text into segments, timed by its tokens, none longer than max_segment_ms.

    Text with no speech gives no segments. A single written word longer than
    max_segment_ms is kept whole: cutting it would need a time no token gives.

    Raises:
        AlignmentError: the tokens do not match the text, or the timings are
            impossible (a negative start, an end before its start, or a segment
            starting before the one ahead of it).
    """
    pieces = list(reconcile(text, tokens))
    segments = [
        _make_segment(part)
        for sentence in _group_into_sentences(pieces)
        for part in _cut_to_max_length(sentence, max_segment_ms)
    ]
    check_order(segments)
    return segments


def _group_into_sentences(pieces: list[Piece]) -> list[list[Piece]]:
    """Cut reconciled pieces into sentences, ending each at a sentence-ending mark.

    Opening brackets, opening quotes and symbols such as $ belong to the sentence
    that follows; other punctuation after an ending mark (the ” in 。”) belongs to
    the sentence just closed. Whitespace between sentences is dropped. Every other
    character is kept somewhere, and in order, so no written text is lost.
    """
    sentences: list[list[Piece]] = []
    current: list[Piece] = []
    current_has_speech = False

    for index, piece in enumerate(pieces):
        if isinstance(piece, TimedToken):
            current.append(piece)
            current_has_speech = True
            continue

        previous = pieces[index - 1] if index > 0 else None
        # An unspoken character joins the next sentence once that sentence has
        # begun, before the first sentence (leading punctuation), or when it
        # opens what follows. Otherwise it closes the previous sentence.
        joins_next_sentence = bool(current) or not sentences or _opens_what_follows(piece, previous)
        if joins_next_sentence:
            current.append(piece)
            if current_has_speech and _ends_sentence(pieces, index):
                sentences.append(current)
                current, current_has_speech = [], False
        elif not piece.isspace():
            sentences[-1].append(piece)

    if current_has_speech:
        sentences.append(current)
    elif sentences:
        # Opening punctuation after the last spoken word has nothing to open.
        sentences[-1].extend(current)
    return sentences


def _ends_sentence(pieces: list[Piece], index: int) -> bool:
    """Whether the unspoken character at index ends a sentence."""
    char = pieces[index]
    if char in SEGMENT_ENDINGS:
        return True
    if char != FULL_STOP:
        return False
    # Past any closing punctuation (`."`, `.)`), the text must leave the word:
    # whitespace or the end. A letter or digit there means the full stop is
    # inside a word (`3.5`, `U.S.'s`).
    for following in pieces[index + 1 :]:
        if isinstance(following, TimedToken):
            return False
        if following.isspace():
            return True
        if not _closes(following):
            return False
    return True


def _closes(char: str) -> bool:
    """Whether a character can close what came before: closing brackets and quotes, ASCII quotes."""
    return unicodedata.category(char) in {"Pe", "Pf"} or char in ASCII_QUOTES


def _opens_what_follows(char: str, previous: Piece | None) -> bool:
    """Whether a character belongs to the text after it: opening brackets and quotes, symbols such as $.

    An ASCII quote opens only after whitespace. A symbol written straight after a
    word belongs to that word (`35℃`).
    """
    if char in ASCII_QUOTES:
        return isinstance(previous, str) and previous.isspace()
    category = unicodedata.category(char)
    if category.startswith("S"):
        return not isinstance(previous, TimedToken)
    return category in {"Ps", "Pi"}


@dataclass(frozen=True)
class _Cut:
    """A place between two written words where a long sentence may be cut."""

    index: int  # where the second part starts, in the sentence's pieces
    after_comma: bool
    gap_ms: int  # silence between the two words; negative if they overlap
    distance_from_middle_ms: int


def _cut_to_max_length(sentence: list[Piece], max_segment_ms: int) -> list[list[Piece]]:
    """Cut a sentence longer than the maximum between words, and each part again, until none is.

    The cut after a comma nearest the middle wins; without a comma, the largest
    gap between words, nearest the middle on a tie (spec §19.7). A part with no
    place to cut, a single written word, is kept whole.
    """
    tokens = [piece for piece in sentence if isinstance(piece, TimedToken)]
    start_ms, end_ms = tokens[0].start_ms, tokens[-1].end_ms
    if end_ms - start_ms <= max_segment_ms:
        return [sentence]

    cuts = list(_places_to_cut(sentence, middle_ms=(start_ms + end_ms) // 2))
    if not cuts:
        return [sentence]
    after_comma = [cut for cut in cuts if cut.after_comma]
    if after_comma:
        best = min(after_comma, key=lambda cut: cut.distance_from_middle_ms)
    else:
        best = max(cuts, key=lambda cut: (cut.gap_ms, -cut.distance_from_middle_ms))

    return _cut_to_max_length(sentence[: best.index], max_segment_ms) + _cut_to_max_length(
        sentence[best.index :], max_segment_ms
    )


def _places_to_cut(sentence: list[Piece], middle_ms: int) -> Iterator[_Cut]:
    """Yield each place between two tokens where one written word ends and the next begins.

    That is where nothing separates the tokens (Mandarin characters), or
    whitespace or CJK punctuation does. Tokens joined only by a symbol are parts
    of one written word sharing one aligned token's time (`3.5`, `1,000`,
    `COVID-19`), and are never cut apart.
    """
    timed = [
        (index, piece) for index, piece in enumerate(sentence) if isinstance(piece, TimedToken)
    ]
    for (before_index, before), (after_index, after) in pairwise(timed):
        between = [
            piece for piece in sentence[before_index + 1 : after_index] if isinstance(piece, str)
        ]
        is_word_boundary = not between or any(c.isspace() or is_cjk(c) for c in between)
        if not is_word_boundary:
            continue
        yield _Cut(
            index=_start_of_second_part(sentence, after_index),
            after_comma=any(c in COMMAS for c in between),
            gap_ms=after.start_ms - before.end_ms,
            distance_from_middle_ms=abs(before.end_ms - middle_ms),
        )


def _start_of_second_part(sentence: list[Piece], next_token_index: int) -> int:
    """Where the second part of a cut starts: whitespace and opening marks go with it, other punctuation stays.

    Walks back from the next token over the unspoken pieces between the two
    words, stopping at the first that belongs to the first part.
    """
    start = next_token_index
    while True:
        last_of_first_part = sentence[start - 1]
        if isinstance(last_of_first_part, TimedToken):
            return start
        # The previous word's token lies further back, so start - 2 is never negative.
        piece_before_it = sentence[start - 2]
        goes_with_second_part = last_of_first_part.isspace() or _opens_what_follows(
            last_of_first_part, piece_before_it
        )
        if not goes_with_second_part:
            return start
        start -= 1


def _make_segment(pieces: list[Piece]) -> Segment:
    tokens = tuple(piece for piece in pieces if isinstance(piece, TimedToken))
    text = "".join(piece.text if isinstance(piece, TimedToken) else piece for piece in pieces)
    return Segment(
        text=text.strip(),
        start_ms=tokens[0].start_ms,
        end_ms=tokens[-1].end_ms,
        tokens=tokens,
    )


def check_order(segments: Sequence[Segment]) -> None:
    """Fail on timings no real speech has: starts below zero, ends before starts, starts going back (spec §19.6).

    Also checked again where segments are stored (`videos.transcripts`).
    """
    previous_start_ms = 0
    for index, segment in enumerate(segments):
        if segment.start_ms < 0:
            raise AlignmentError(
                f"Segment {index} starts before the audio, at {segment.start_ms} ms"
            )
        if segment.end_ms < segment.start_ms:
            raise AlignmentError(f"Segment {index} ends before it starts")
        if segment.start_ms < previous_start_ms:
            raise AlignmentError(f"Segment {index} starts before the previous segment")
        previous_start_ms = segment.start_ms
