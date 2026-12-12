"""WI-020 C1: what is searched for is what was typed, trimmed; nothing, or too much, is refused before the library is read."""

import pytest

from nt2w.search.service import (
    MAX_QUERY_CHARACTERS,
    EmptySearch,
    SearchTooLong,
    UnsearchableCharacter,
    search_text,
)


def test_surrounding_whitespace_is_trimmed_and_inner_whitespace_kept() -> None:
    assert search_text("  AI  Singapore \n") == "AI  Singapore"
    assert search_text("　新加坡　") == "新加坡"  # the ideographic space too


@pytest.mark.parametrize("typed", ["", "   ", "\t\n", "　"])
def test_c1_an_empty_search_is_refused(typed: str) -> None:
    with pytest.raises(EmptySearch):
        search_text(typed)


def test_c1_a_search_longer_than_the_limit_is_refused() -> None:
    assert search_text("a" * MAX_QUERY_CHARACTERS) == "a" * MAX_QUERY_CHARACTERS
    with pytest.raises(SearchTooLong):
        search_text("a" * (MAX_QUERY_CHARACTERS + 1))


def test_c1_a_nul_character_is_refused() -> None:
    """PostgreSQL refuses a NUL in a parameter; refused here, it is a 422 and not a failure."""
    with pytest.raises(UnsearchableCharacter):
        search_text("sing\x00")
