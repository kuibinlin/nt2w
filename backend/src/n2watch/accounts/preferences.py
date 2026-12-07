"""A user's time zone: the one they chose, or the operator's default until they choose one.

Every feature that turns local dates or times into moments asks here, so
that first syncs, schedules, manual checks and search dates all read the
same zone. Zones are names in the server's own tz database, so that a stored
zone always loads.
"""

from functools import cache
from zoneinfo import ZoneInfo, available_timezones

from n2watch.accounts.tables import User

# The tz database's areas whose zones are named after a place ("Asia/Singapore").
# Its other names are older aliases ("Singapore", "US/Eastern"), still accepted.
_PLACE_AREAS = frozenset(
    {
        "Africa",
        "America",
        "Antarctica",
        "Arctic",
        "Asia",
        "Atlantic",
        "Australia",
        "Europe",
        "Indian",
        "Pacific",
    }
)


def user_timezone(user: User, default: ZoneInfo) -> ZoneInfo:
    """The zone the user's local dates and times are in."""
    return ZoneInfo(user.timezone) if user.timezone is not None else default


def is_known_timezone(name: str) -> bool:
    """Whether `name` is a zone of the server's tz database, so that it will load."""
    return name in _known_timezones()


@cache
def offered_timezones() -> list[str]:
    """The zones a person chooses from: those named after a place, and UTC, sorted."""
    return sorted(
        name for name in _known_timezones() if name.split("/")[0] in _PLACE_AREAS or name == "UTC"
    )


@cache
def _known_timezones() -> frozenset[str]:
    # Read from disk once: the tz database does not change while a process runs.
    return frozenset(available_timezones())
