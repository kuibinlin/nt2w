"""Where a search's text occurs in a transcript, a title or a summary, and how to show it (FR-12, FR-13).

Pure logic: the database has already found the video, and has given each text
in two forms of equal length: as shown (NFC) and as compared (NFC in lower
case; see `search/normalisation.py`). Occurrences are found in the compared
form and highlighted in the shown one.

A transcript is searched as one text: its segments joined by the rule that
made its full text (WI-007), so that a phrase spoken across two segments is
found, and each occurrence is mapped back to the segments it touches.
"""

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass

from n2watch.transcription.joining import join_with_offsets

EXCERPT_CONTEXT_CHARACTERS = 80
"""How much of a summary is shown either side of its first occurrence."""

ELLIPSIS = "…"


@dataclass(frozen=True)
class ComparableText:
    """A text as shown, and the same text as compared: equal in length, character for character."""

    shown: str
    compared: str

    def __post_init__(self) -> None:
        if len(self.shown) != len(self.compared):
            # The database's lower() is expected to map one character to one,
            # as libc collations do (WI-020); an ICU collation would not.
            raise ValueError("a normalised text changed length in lower case")


@dataclass(frozen=True)
class SegmentText:
    segment_index: int
    start_ms: int
    end_ms: int
    text: ComparableText


@dataclass(frozen=True)
class TextRun:
    """A stretch of text, shown as plain text; highlighted where it is an occurrence of the search."""

    text: str
    highlighted: bool


@dataclass(frozen=True)
class TranscriptPlace:
    """Consecutive segments holding one or more occurrences, shown together with their time.

    `start_ms` is the start of the first segment an occurrence touches: where
    playback should begin (FR-12, AC-14).
    """

    segment_index: int
    start_ms: int
    end_ms: int
    runs: tuple[TextRun, ...]


@dataclass(frozen=True)
class TranscriptMatches:
    occurrence_count: int
    places: tuple[TranscriptPlace, ...]
    """In time order, at most the number asked for."""
    more_places: bool
    """The transcript has places after the last of `places`."""


def find_occurrences(compared_text: str, compared_query: str) -> list[tuple[int, int]]:
    """Every occurrence of the query in the text, left to right, not overlapping, as [start, end)."""
    occurrences: list[tuple[int, int]] = []
    start = compared_text.find(compared_query)
    while start != -1:
        end = start + len(compared_query)
        occurrences.append((start, end))
        start = compared_text.find(compared_query, end)
    return occurrences


def highlight(text: ComparableText, compared_query: str) -> tuple[TextRun, ...]:
    """The whole text as runs, with every occurrence of the query highlighted."""
    return _runs(text.shown, find_occurrences(text.compared, compared_query))


def excerpt(text: ComparableText, compared_query: str) -> tuple[TextRun, ...] | None:
    """A stretch of the text around its first occurrence, highlighted, or None if there is none.

    For summaries, which are too long to show whole in a result.
    """
    occurrences = find_occurrences(text.compared, compared_query)
    if not occurrences:
        return None
    first_start, first_end = occurrences[0]
    start = max(0, first_start - EXCERPT_CONTEXT_CHARACTERS)
    end = min(len(text.shown), first_end + EXCERPT_CONTEXT_CHARACTERS)
    inside = [
        (occurrence_start - start, min(occurrence_end, end) - start)
        for occurrence_start, occurrence_end in occurrences
        if occurrence_start < end
    ]
    runs = list(_runs(text.shown[start:end], inside))
    if start > 0:
        runs.insert(0, TextRun(ELLIPSIS, highlighted=False))
    if end < len(text.shown):
        runs.append(TextRun(ELLIPSIS, highlighted=False))
    return tuple(runs)


def transcript_matches(
    segments: Sequence[SegmentText], compared_query: str, max_places: int
) -> TranscriptMatches:
    """Every occurrence of the query in the transcript, and the first `max_places` places that show them.

    Occurrences whose segments overlap are shown as one place, so that no
    segment's text is shown twice.
    """
    shown, starts = join_with_offsets(segment.text.shown for segment in segments)
    compared = _join_like(starts, [segment.text.compared for segment in segments])
    occurrences = find_occurrences(compared, compared_query)

    places: list[_Place] = []
    more_places = False
    for start, end in occurrences:
        first = bisect_right(starts, start) - 1
        last = bisect_right(starts, end - 1) - 1
        if places and first <= places[-1].last:
            places[-1].last = max(places[-1].last, last)
            places[-1].occurrences.append((start, end))
        elif len(places) < max_places:
            places.append(_Place(first, last, [(start, end)]))
        else:
            more_places = True
            break

    return TranscriptMatches(
        occurrence_count=len(occurrences),
        places=tuple(place.shown(segments, starts, shown) for place in places),
        more_places=more_places,
    )


@dataclass
class _Place:
    """A place being gathered: indexes into the segments, and occurrences in the joined text."""

    first: int
    last: int
    occurrences: list[tuple[int, int]]

    def shown(
        self, segments: Sequence[SegmentText], starts: Sequence[int], joined: str
    ) -> TranscriptPlace:
        begin = starts[self.first]
        end = starts[self.last] + len(segments[self.last].text.shown)
        return TranscriptPlace(
            segment_index=segments[self.first].segment_index,
            start_ms=segments[self.first].start_ms,
            end_ms=segments[self.last].end_ms,
            runs=_runs(
                joined[begin:end],
                [
                    (start - begin, occurrence_end - begin)
                    for start, occurrence_end in self.occurrences
                ],
            ),
        )


def _join_like(starts: Sequence[int], texts: Sequence[str]) -> str:
    """Join texts with the spaces `join_with_offsets` put between their equal-length counterparts."""
    pieces: list[str] = []
    position = 0
    for start, text in zip(starts, texts, strict=True):
        pieces.append(" " * (start - position))
        pieces.append(text)
        position = start + len(text)
    return "".join(pieces)


def _runs(text: str, occurrences: Sequence[tuple[int, int]]) -> tuple[TextRun, ...]:
    """The text cut into plain and highlighted runs, given ordered, non-overlapping occurrences."""
    runs: list[TextRun] = []
    position = 0
    for start, end in occurrences:
        if start > position:
            runs.append(TextRun(text[position:start], highlighted=False))
        runs.append(TextRun(text[start:end], highlighted=True))
        position = end
    if position < len(text):
        runs.append(TextRun(text[position:], highlighted=False))
    return tuple(runs)
