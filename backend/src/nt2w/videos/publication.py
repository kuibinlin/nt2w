"""Which videos were published on the dates a person chose, read in their time zone (FR-13).

Search and the Videos list filter by the same rule, so that a date means the
same on both pages: the person's own calendar day. A video known only by its
date (ADR-0011) counts by that date as YouTube gave it.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, or_

from nt2w.videos.tables import Video

EARLIEST_DATE = date(2005, 1, 1)
"""YouTube has no videos from before 2005."""
LATEST_DATE = date(9000, 1, 1)
"""Far beyond any publication, and far enough from the calendar's end that a day can be added."""


def published_on_dates(
    published_from: date | None, published_to: date | None, user_timezone: ZoneInfo
) -> list[ColumnElement[bool]]:
    """The conditions for a video published from `published_from` to `published_to`, both included.

    Either date may be missing, for no limit on that side.
    """
    conditions: list[ColumnElement[bool]] = []
    if published_from is not None:
        conditions.append(_published_on_or_after(published_from, user_timezone))
    if published_to is not None:
        conditions.append(~_published_on_or_after(published_to + timedelta(days=1), user_timezone))
    return conditions


def _published_on_or_after(day: date, user_timezone: ZoneInfo) -> ColumnElement[bool]:
    """A video published on `day` or later in the user's timezone; a video known only by its date, by that date."""
    start = datetime.combine(day, time(), user_timezone).astimezone(UTC)
    return or_(
        and_(Video.published_at.is_not(None), Video.published_at >= start),
        and_(Video.published_at.is_(None), Video.publication_date >= day),
    )
