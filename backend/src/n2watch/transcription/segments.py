"""Group reconciled text into timed, sentence-like segments: the canonical transcript (FR-10).

A segment runs to a sentence-ending mark, starts at its first token's start and
ends at its last token's end (spec §19.6, steps 3 and 4). Times are never
estimated: they come from the tokens.
"""

import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from n2watch.transcription.reconciliation import AlignmentError, Piece, TimedToken, reconcile

# Chinese endings and the ASCII question and exclamation marks. The ASCII full
# stop needs a rule of its own, so that "3.5" does not end a segment: M3 slice 2
# (spec §19.7, AC-28).
SEGMENT_ENDINGS = frozenset("。？！?!")


@dataclass(frozen=True)
class Segment:
    """A sentence-like stretch of the transcript, its time range and the timed tokens inside it."""

    text: str
    start_ms: int
    end_ms: int
    tokens: tuple[TimedToken, ...]


def build_segments(text: str, tokens: Sequence[TimedToken]) -> list[Segment]:
    """Split recognised text into segments, timed by its tokens.

    Text with no speech gives no segments.

    Raises:
        AlignmentError: the tokens do not match the text, or the timings are
            impossible (a negative start, an end before its start, or a segment
            starting before the one ahead of it).
    """
    segments = _group_into_segments(reconcile(text, tokens))
    _check_order(segments)
    return segments


def _group_into_segments(pieces: Iterable[Piece]) -> list[Segment]:
    """Cut reconciled pieces into segments, ending each at a sentence-ending mark.

    Opening brackets, opening quotes and symbols such as $ belong to the segment
    that follows; other punctuation after an ending mark (the ” in 。”) belongs to
    the segment just closed. Whitespace between segments is dropped. Every other
    character is kept somewhere, and in order, so no written text is lost.
    """
    segments: list[Segment] = []
    text_parts: list[str] = []
    tokens: list[TimedToken] = []

    for piece in pieces:
        if isinstance(piece, TimedToken):
            text_parts.append(piece.text)
            tokens.append(piece)
            continue

        # An unspoken character joins the next segment once that segment has
        # begun, before the first segment (leading punctuation), or when it
        # opens what follows. Otherwise it closes the previous segment.
        joins_next_segment = bool(text_parts) or not segments or _opens_what_follows(piece)
        if joins_next_segment:
            text_parts.append(piece)
            if tokens and piece in SEGMENT_ENDINGS:
                segments.append(_make_segment(text_parts, tokens))
                text_parts, tokens = [], []
        elif not piece.isspace():
            segments[-1] = replace(segments[-1], text=segments[-1].text + piece)

    if tokens:
        segments.append(_make_segment(text_parts, tokens))
    elif segments and text_parts:
        # Opening punctuation after the last spoken word has nothing to open.
        segments[-1] = replace(segments[-1], text=segments[-1].text + "".join(text_parts).strip())
    return segments


def _make_segment(text_parts: list[str], tokens: list[TimedToken]) -> Segment:
    return Segment(
        text="".join(text_parts).strip(),
        start_ms=tokens[0].start_ms,
        end_ms=tokens[-1].end_ms,
        tokens=tuple(tokens),
    )


def _opens_what_follows(char: str) -> bool:
    """Whether a character belongs to the text after it: opening brackets and quotes, symbols such as $."""
    category = unicodedata.category(char)
    return category in {"Ps", "Pi"} or category.startswith("S")


def _check_order(segments: list[Segment]) -> None:
    """Fail on timings no real speech has: starts below zero, ends before starts, starts going back (spec §19.6)."""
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
