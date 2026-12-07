"""Sync windows, and whether an upload's publication falls inside one (FR-04, FR-06, ADR-0011).

A window is a span of real time in UTC, start inclusive and end exclusive. A
publication is either an exact moment or a calendar date alone; a date alone
is never turned into a made-up time. Pure: no database, web or queue.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

# Initial synchronisation covers today up to run start, yesterday and the day
# before yesterday: three calendar dates, not 72 hours (FR-04).
INITIAL_SYNC_DATES = 3

# The time zones furthest ahead of and behind UTC. A date given without its
# zone could have been written in any of them (ADR-0011).
EARLIEST_ZONE = timezone(timedelta(hours=14))
LATEST_ZONE = timezone(timedelta(hours=-12))


@dataclass(frozen=True)
class SyncWindow:
    """From `start` (inclusive) to `end` (exclusive), both timezone-aware."""

    start: datetime
    end: datetime


@dataclass(frozen=True)
class Publication:
    """When an upload was published, as precisely as YouTube said.

    `published_at` is the exact moment, or None when YouTube gave only the
    date. `publication_date` is the UTC date of `published_at`, or the date
    YouTube gave.
    """

    publication_date: date
    published_at: datetime | None = None

    @classmethod
    def exact(cls, published_at: datetime) -> Publication:
        return cls(published_at.astimezone(UTC).date(), published_at.astimezone(UTC))

    @classmethod
    def date_only(cls, publication_date: date) -> Publication:
        return cls(publication_date)

    @property
    def earliest_possible(self) -> datetime:
        if self.published_at is not None:
            return self.published_at
        return datetime.combine(self.publication_date, time.min, EARLIEST_ZONE)

    @property
    def latest_possible(self) -> datetime:
        """The last moment it could have been published; for an exact one, that moment itself."""
        if self.published_at is not None:
            return self.published_at
        next_day = self.publication_date + timedelta(days=1)
        return datetime.combine(next_day, time.min, LATEST_ZONE) - timedelta(microseconds=1)


def initial_sync_window(run_start: datetime, user_timezone: ZoneInfo) -> SyncWindow:
    """The first sync's window: from local midnight two dates before the run up to the run's start.

    Midnight is the first moment of the local date. Where a daylight-saving
    change skips midnight, Python's rules give the moment the date really
    begins; where midnight happens twice, the first.
    """
    local_today = run_start.astimezone(user_timezone).date()
    first_date = local_today - timedelta(days=INITIAL_SYNC_DATES - 1)
    local_midnight = datetime.combine(first_date, time.min, user_timezone)
    return SyncWindow(start=local_midnight.astimezone(UTC), end=run_start.astimezone(UTC))


def may_be_in_window(publication: Publication, window: SyncWindow) -> bool:
    """Whether the upload belongs to the window.

    Exact: its moment is in the window. Date only: some moment of that date,
    in some time zone, is in the window, so that no upload in it is missed
    (ADR-0011).
    """
    return publication.earliest_possible < window.end and (
        publication.latest_possible >= window.start
    )
