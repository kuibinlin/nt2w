"""A user's time zone: the one they chose, or the operator's default until they choose one.

Every feature that turns local dates or times into moments asks here, so
that first syncs, schedules, manual checks and search dates all read the
same zone. A user may choose only a current, place-named zone of the
server's tz database (its zone.tab, and UTC), never an old alias such as
"US/Eastern", which a newer tz database may no longer ship.
"""

from functools import cache
from pathlib import Path
from zoneinfo import TZPATH, ZoneInfo, ZoneInfoNotFoundError, available_timezones

import structlog

from n2watch.accounts.tables import User

logger = structlog.stdlib.get_logger(__name__)

# The tz database's table of current zones, one row per country and zone.
ZONE_TABLE = "zone.tab"


def user_timezone(user: User, default: ZoneInfo) -> ZoneInfo:
    """The zone the user's local dates and times are in.

    A stored zone that no longer loads (the server's tz database changed
    under it) is logged and read as the operator's default, so that one
    user's setting can never stop the scheduler for everyone, and the user
    can still open the Settings page to choose again.
    """
    if user.timezone is None:
        return default
    try:
        return ZoneInfo(user.timezone)
    except ZoneInfoNotFoundError:
        logger.warning("a user's time zone does not load; the default applies", user_id=user.id)
        return default


def is_offered_timezone(name: str) -> bool:
    """Whether a user may choose `name`."""
    return name in _offered()


def offered_timezones() -> list[str]:
    """The zones a person chooses from, sorted."""
    return sorted(_offered())


@cache
def _offered() -> frozenset[str]:
    # Read from disk once: the tz database does not change while a process runs.
    loadable = available_timezones()
    for directory in TZPATH:
        table = Path(directory) / ZONE_TABLE
        if table.is_file():
            current = {
                line.split("\t")[2]
                for line in table.read_text(encoding="utf-8").splitlines()
                if line and not line.startswith("#")
            }
            return frozenset((current | {"UTC"}) & loadable)
    raise RuntimeError(f"The tz database has no {ZONE_TABLE} (looked in {TZPATH}).")
