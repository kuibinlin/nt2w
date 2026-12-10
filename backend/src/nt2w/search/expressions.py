"""The SQL expressions search compares, orders and indexes by, written once so that queries and indexes match.

PostgreSQL uses an expression index only for a query that repeats its
expression, so `tables.py` builds the indexes from these same functions.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, DateTime, SQLColumnExpression, cast, func, literal_column

from nt2w.videos.tables import Video


def shown(text: SQLColumnExpression[Any]) -> ColumnElement[str]:
    """The text in Unicode NFC: what a result shows, and what is compared, before lower case (OD-19)."""
    return func.normalize(text, literal_column("NFC"))


def searchable(text: SQLColumnExpression[Any]) -> ColumnElement[str]:
    """The text as search compares it: NFC, then lower case (OD-19).

    Query and text go through this one expression, in the database, so that
    the index, the filter and the highlighting can never disagree. The
    transcript and summary columns `searchable_transcript` and `searchable_text`
    are this expression, stored by the database. The database's collation is
    libc (as in Compose's PostgreSQL image), whose lower() maps each character
    to exactly one, so the result is as long as `shown(text)`.
    """
    return func.lower(shown(text))


def publication_time() -> ColumnElement[datetime]:
    """When a video was published, for ordering: the moment, or 00:00 UTC of its date when only that is known."""
    return func.coalesce(
        Video.published_at, func.timezone("UTC", cast(Video.publication_date, DateTime))
    )
