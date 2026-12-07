"""Request and response bodies of the preferences routes."""

from pydantic import BaseModel, Field, field_validator

from n2watch.accounts.tables import MAX_LEAD_IN_SECONDS, MAX_TIMEZONE_LENGTH
from n2watch.accounts.timezones import is_offered_timezone


class PreferencesUpdate(BaseModel):
    """The user's settings, all of them: a PUT replaces both.

    Whose settings they are comes from the session; a field naming a user is
    ignored, like any other field not listed here.
    """

    timezone: str = Field(min_length=1, max_length=MAX_TIMEZONE_LENGTH)
    """An IANA name, such as Asia/Singapore."""
    lead_in_seconds: int = Field(ge=0, le=MAX_LEAD_IN_SECONDS, strict=True)

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        if not is_offered_timezone(value):
            raise ValueError("Choose a time zone from the list, such as Asia/Singapore.")
        return value


class PreferencesResponse(BaseModel):
    timezone: str
    """The zone the user's dates and times are in: their own, or the operator's default."""
    timezone_is_default: bool
    """The user has not chosen a zone: the operator's default applies."""
    lead_in_seconds: int
    """How many seconds before a moment the user's playback links start."""
    max_lead_in_seconds: int
    timezones: list[str]
    """The zones a user may choose, sorted."""
