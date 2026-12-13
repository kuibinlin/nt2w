"""Request and response bodies of the schedule and sync request routes.

Channels are named by their YouTube ID (ADR-0002). Nothing here names
another user, and a run's error text stays in the database and the logs: the
page says in plain words what a failure means.
"""

import uuid
from datetime import date, datetime, time

from pydantic import BaseModel, Field, field_validator, model_validator

from nt2w.channels.links import channel_url
from nt2w.channels.schemas import ChannelResponse
from nt2w.channels.tables import SyncTrigger
from nt2w.core.settings import MAX_CHECK_TIMES
from nt2w.scheduling.progress import Progress, RequestProgress, RunProgress
from nt2w.scheduling.schedules import UserSchedule


class ScheduleUpdate(BaseModel):
    """Either check times or an interval: give one, and leave the other empty."""

    check_times: list[time] = Field(default=[], max_length=MAX_CHECK_TIMES)
    """Local times of day, in whole minutes, such as "08:00"."""
    interval_minutes: int | None = Field(default=None, ge=1, le=24 * 60)
    enabled: bool

    @field_validator("check_times")
    @classmethod
    def _distinct_whole_minutes(cls, value: list[time]) -> list[time]:
        if len(set(value)) != len(value):
            raise ValueError("List each time once.")
        if any(check_time.second or check_time.microsecond for check_time in value):
            raise ValueError("Use whole minutes, such as 08:00.")
        if any(check_time.tzinfo for check_time in value):
            raise ValueError("Give local times, without a time zone.")
        return sorted(value)

    @model_validator(mode="after")
    def _times_or_interval(self) -> ScheduleUpdate:
        if bool(self.check_times) == (self.interval_minutes is not None):
            raise ValueError("Give check times or an interval, not both and not neither.")
        return self


class ScheduleResponse(BaseModel):
    check_times: list[time]
    interval_minutes: int | None
    enabled: bool
    next_check_at: datetime | None
    """None while automatic checks are paused."""
    is_default: bool
    """The user has not saved a schedule of their own: the operator's default applies."""
    timezone: str
    """The time zone the check times are read in (IANA name)."""
    timezone_is_default: bool
    """The user has not chosen a zone: the operator's default applies."""
    min_interval_minutes: int
    max_check_days: int
    """The most dates one check of past dates may cover (`NT2W_SYNC_MAX_DAYS`)."""

    @classmethod
    def of(
        cls,
        schedule: UserSchedule,
        timezone: str,
        timezone_is_default: bool,
        min_interval_minutes: int,
        max_check_days: int,
    ) -> ScheduleResponse:
        return cls(
            check_times=schedule.check_times,
            interval_minutes=schedule.interval_minutes,
            enabled=schedule.enabled,
            next_check_at=schedule.next_run_at,
            is_default=schedule.is_default,
            timezone=timezone,
            timezone_is_default=timezone_is_default,
            min_interval_minutes=min_interval_minutes,
            max_check_days=max_check_days,
        )


class NewSyncRequest(BaseModel):
    from_date: date
    """The first local date to check."""
    to_date: date
    """The last local date to check, inclusive; the same as from_date for one date."""
    subscription_id: uuid.UUID | None = None
    """One of the user's subscriptions; leave it out to check all of them that are switched on."""


class SyncRunResponse(BaseModel):
    channel: ChannelResponse
    status: Progress
    window_start: datetime
    window_end: datetime
    window_shortened: bool
    """The window was cut to the operator's limit: uploads before its start were not looked for."""
    discovered_count: int | None
    """Eligible uploads found in the window, new or already known; set once it succeeded."""
    completed_at: datetime | None

    @classmethod
    def of(cls, run: RunProgress) -> SyncRunResponse:
        return cls(
            channel=ChannelResponse(
                youtube_channel_id=run.channel.youtube_channel_id,
                name=run.channel.name,
                youtube_url=channel_url(run.channel.youtube_channel_id),
            ),
            status=run.progress,
            window_start=run.run.window_start,
            window_end=run.run.window_end,
            window_shortened=run.run.window_shortened,
            discovered_count=run.run.discovered_count,
            completed_at=run.run.completed_at,
        )


class SyncRequestResponse(BaseModel):
    id: uuid.UUID
    trigger: SyncTrigger
    status: Progress
    created_at: datetime
    from_date: date | None
    """For a manual request: the first local date asked for."""
    to_date: date | None
    runs: list[SyncRunResponse]
    """One per channel checked, in the order of the channels' names."""

    @classmethod
    def of(cls, found: RequestProgress) -> SyncRequestResponse:
        request = found.request
        return cls(
            id=request.id,
            trigger=request.trigger_type,
            status=found.progress,
            created_at=request.created_at,
            from_date=request.from_date,
            to_date=request.to_date,
            runs=[SyncRunResponse.of(run) for run in found.runs],
        )


class AcceptedSyncRequest(SyncRequestResponse):
    already_requested: bool
    """The same dates and channels were already being checked: this is that request."""


class SyncRequestList(BaseModel):
    items: list[SyncRequestResponse]
    next_cursor: str | None
    """Pass it as `cursor` for the next page; null on the last page."""
