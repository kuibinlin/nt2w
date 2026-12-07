"""Cursor pagination, the one way lists are read in pages (ADR-0002).

A list is ordered by a time and then by ID, which makes every position in it
unique. A page is the items after a position; its `next_cursor` encodes the
position of its last item, and is absent on the last page. Items added while
someone reads never shift the pages they have yet to read.

The cursor is opaque to clients but neither secret nor signed: a made-up one
only moves where a page starts, since the query that reads the page still
applies the access rule.
"""

import base64
import binascii
import json
import uuid
from dataclasses import dataclass
from datetime import datetime

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 100


class InvalidCursor(ValueError):
    """The cursor was not made by `encode_cursor`."""


@dataclass(frozen=True)
class ListPosition:
    """The place of an item in a list ordered by (time, id)."""

    time: datetime
    id: uuid.UUID


def encode_cursor(position: ListPosition) -> str:
    text = json.dumps([position.time.isoformat(), str(position.id)])
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> ListPosition:
    """The position a cursor encodes.

    Raises:
        InvalidCursor: the cursor is malformed, or holds anything but an aware time and a UUID.
    """
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        time_text, id_text = json.loads(base64.urlsafe_b64decode(padded))
        if not isinstance(time_text, str) or not isinstance(id_text, str):
            raise InvalidCursor
        position = ListPosition(datetime.fromisoformat(time_text), uuid.UUID(id_text))
    except (binascii.Error, UnicodeDecodeError, TypeError, ValueError) as error:
        raise InvalidCursor from error
    if position.time.tzinfo is None:
        raise InvalidCursor
    return position
