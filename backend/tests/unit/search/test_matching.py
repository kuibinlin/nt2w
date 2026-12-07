"""Finding a search's occurrences in a transcript, a title or a summary, and cutting text into highlighted runs.

The compared form is made here with str.lower(), standing in for the
database's lower(), which is what gives it in the running application.
"""

import pytest

from n2watch.search.matching import (
    EXCERPT_CONTEXT_CHARACTERS,
    ComparableText,
    SegmentText,
    TextRun,
    excerpt,
    find_occurrences,
    highlight,
    transcript_matches,
)


def comparable(text: str) -> ComparableText:
    return ComparableText(shown=text, compared=text.lower())


def segments(*texts: str) -> list[SegmentText]:
    """Segments of ten seconds each, the first at index 0."""
    return [
        SegmentText(index, index * 10_000, index * 10_000 + 9_000, comparable(text))
        for index, text in enumerate(texts)
    ]


def plain(text: str) -> TextRun:
    return TextRun(text, highlighted=False)


def marked(text: str) -> TextRun:
    return TextRun(text, highlighted=True)


def test_occurrences_are_found_left_to_right_without_overlapping() -> None:
    assert find_occurrences("singing sing", "sing") == [(0, 4), (8, 12)]
    assert find_occurrences("aaaa", "aa") == [(0, 2), (2, 4)]
    assert find_occurrences("nothing here", "sing") == []


def test_a_highlighted_text_keeps_its_case_and_every_character() -> None:
    assert highlight(comparable("SINGAPORE and Singapore"), "sing") == (
        marked("SING"),
        plain("APORE and "),
        marked("Sing"),
        plain("apore"),
    )


def test_text_that_looks_like_markup_stays_plain_text() -> None:
    """C4: runs are text; the page renders them as text nodes, never as HTML."""
    runs = highlight(comparable("<script>alert(1)</script> sing"), "sing")

    assert runs == (plain("<script>alert(1)</script> "), marked("sing"))


def test_ac14_a_phrase_spoken_across_two_segments_is_found_and_starts_at_the_first() -> None:
    """AC-14: the segments are joined by WI-007's rule, so the boundary is a space in English."""
    transcript = segments("We went to", "AI Singapore last week.", "Then home.")

    matches = transcript_matches(transcript, "to ai singapore", max_places=10)

    assert matches.occurrence_count == 1
    (place,) = matches.places
    assert (place.segment_index, place.start_ms, place.end_ms) == (0, 0, 19_000)
    assert place.runs == (plain("We went "), marked("to AI Singapore"), plain(" last week."))


def test_ac14_a_mandarin_phrase_across_two_segments_is_found_with_no_space_added() -> None:
    """AC-14 and AC-13: no space is put between Han characters at the boundary."""
    transcript = segments("我们去了新", "加坡政府。")

    matches = transcript_matches(transcript, "新加坡", max_places=10)

    (place,) = matches.places
    assert place.segment_index == 0
    assert place.runs == (plain("我们去了"), marked("新加坡"), plain("政府。"))


def test_occurrences_in_one_segment_are_one_place_in_time_order() -> None:
    transcript = segments("sing, sing", "nothing", "using it")

    matches = transcript_matches(transcript, "sing", max_places=10)

    assert matches.occurrence_count == 3
    assert [place.segment_index for place in matches.places] == [0, 2]
    assert matches.places[0].runs == (marked("sing"), plain(", "), marked("sing"))


def test_an_occurrence_in_a_segment_already_shown_joins_that_place() -> None:
    """The second segment is shown once, with both occurrences, not again on its own."""
    transcript = segments("one two", "three two three", "four")

    matches = transcript_matches(transcript, "two three", max_places=10)

    assert matches.occurrence_count == 2
    (place,) = matches.places
    assert (place.segment_index, place.end_ms) == (0, 19_000)
    assert place.runs == (plain("one "), marked("two three"), plain(" "), marked("two three"))


def test_every_occurrence_is_counted_but_only_the_first_places_are_shown() -> None:
    """C3."""
    transcript = segments(*(f"sing number {n}." for n in range(30)))

    matches = transcript_matches(transcript, "sing", max_places=5)

    assert matches.occurrence_count == 30
    assert [place.segment_index for place in matches.places] == [0, 1, 2, 3, 4]
    assert matches.more_places
    assert not transcript_matches(transcript, "sing", max_places=30).more_places


def test_a_transcript_with_no_occurrence_has_no_places() -> None:
    assert transcript_matches(segments("hello"), "sing", max_places=5).places == ()
    assert transcript_matches([], "sing", max_places=5).occurrence_count == 0


def test_a_summary_excerpt_is_cut_around_its_first_occurrence() -> None:
    before = "x" * (EXCERPT_CONTEXT_CHARACTERS + 10)
    after = "y" * (EXCERPT_CONTEXT_CHARACTERS + 10)

    runs = excerpt(comparable(f"{before}Sing{after}"), "sing")

    assert runs == (
        plain("…"),
        plain("x" * EXCERPT_CONTEXT_CHARACTERS),
        marked("Sing"),
        plain("y" * EXCERPT_CONTEXT_CHARACTERS),
        plain("…"),
    )


def test_a_short_summary_is_shown_whole_with_every_occurrence() -> None:
    assert excerpt(comparable("Sing and sing."), "sing") == (
        marked("Sing"),
        plain(" and "),
        marked("sing"),
        plain("."),
    )
    assert excerpt(comparable("Nothing."), "zzz") is None


def test_a_text_whose_compared_form_changes_length_is_refused() -> None:
    with pytest.raises(ValueError, match="changed length"):
        ComparableText(shown="İ", compared="i̇")
