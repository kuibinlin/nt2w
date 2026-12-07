"""WI-009 C7: a cursor carries a list position and nothing else (ADR-0002)."""

import base64
import uuid
from datetime import UTC, datetime

import pytest

from n2watch.core.pagination import InvalidCursor, ListPosition, decode_cursor, encode_cursor


def test_a_cursor_gives_back_the_position_it_was_made_from_to_the_microsecond() -> None:
    position = ListPosition(datetime(2026, 12, 8, 9, 30, 1, 123456, tzinfo=UTC), uuid.uuid4())

    cursor = encode_cursor(position)

    assert decode_cursor(cursor) == position
    assert cursor.isascii() and "=" not in cursor and "/" not in cursor and "+" not in cursor


def _cursor_of(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "cursor",
    [
        "",
        "not a cursor",
        "%%%",
        _cursor_of("[]"),
        _cursor_of('["2026-12-08T09:30:00+00:00"]'),
        _cursor_of('["yesterday", "0b6f2c64-8a52-4c3e-9f55-1d8d5e0f7a10"]'),
        _cursor_of('["2026-12-08T09:30:00+00:00", "not-a-uuid"]'),
        # A time without its zone cannot be compared with the stored, zoned times.
        _cursor_of('["2026-12-08T09:30:00", "0b6f2c64-8a52-4c3e-9f55-1d8d5e0f7a10"]'),
        _cursor_of('{"time": 1}'),
        _cursor_of("[1, 2]"),
        _cursor_of('["2026-12-08T09:30:00+00:00", 5]'),
        _cursor_of('["2026-12-08T09:30:00+00:00", [1]]'),
    ],
)
def test_anything_not_made_by_encode_cursor_is_refused(cursor: str) -> None:
    with pytest.raises(InvalidCursor):
        decode_cursor(cursor)
