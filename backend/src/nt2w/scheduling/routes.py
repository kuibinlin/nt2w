"""The user's schedule, and the checks of their channels: started by hand, and followed (spec section 11).

Every route takes the signed-in user from the session. A schedule has no ID
in the address: each user has one, their own. A sync request or subscription
that is someone else's is answered exactly as one that does not exist.
"""

import math
from http import HTTPStatus
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query

from nt2w.accounts.sessions import CurrentUser
from nt2w.accounts.tables import User
from nt2w.accounts.timezones import user_timezone
from nt2w.core.dependencies import AppSettings, DatabaseSession
from nt2w.core.ids import parse_resource_id
from nt2w.core.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    InvalidCursor,
    ListPosition,
    decode_cursor,
    encode_cursor,
)
from nt2w.core.problems import FieldError, ProblemCode, ProblemError
from nt2w.scheduling import manual, progress, schedules
from nt2w.scheduling.schemas import (
    AcceptedSyncRequest,
    NewSyncRequest,
    ScheduleResponse,
    ScheduleUpdate,
    SyncRequestList,
    SyncRequestResponse,
)

router = APIRouter(tags=["schedule and sync requests"])


@router.get("/schedule")
async def read_schedule(
    user: CurrentUser, session: DatabaseSession, settings: AppSettings
) -> ScheduleResponse:
    timezone = user_timezone(user, settings.default_timezone)
    schedule = await schedules.get_schedule(session, settings, user.id, timezone)
    return _schedule_response(schedule, timezone, user, settings)


@router.put("/schedule")
async def save_schedule(
    change: ScheduleUpdate, user: CurrentUser, session: DatabaseSession, settings: AppSettings
) -> ScheduleResponse:
    timezone = user_timezone(user, settings.default_timezone)
    try:
        schedule = await schedules.save_schedule(
            session,
            settings,
            user.id,
            timezone,
            change.check_times,
            change.interval_minutes,
            change.enabled,
        )
    except schedules.IntervalTooShort:
        minimum = settings.schedule_min_interval_minutes
        raise _field_problem(
            "interval_minutes", f"Check at most every {minimum} minutes."
        ) from None
    return _schedule_response(schedule, timezone, user, settings)


@router.post("/sync-requests", status_code=HTTPStatus.ACCEPTED)
async def request_sync(
    body: NewSyncRequest, user: CurrentUser, session: DatabaseSession, settings: AppSettings
) -> AcceptedSyncRequest:
    """Start a check of the dates; answer at once with its ID and status, without waiting on YouTube."""
    try:
        request_id, is_new = await manual.request_manual_sync(
            session,
            settings,
            user.id,
            user_timezone(user, settings.default_timezone),
            body.from_date,
            body.to_date,
            body.subscription_id,
        )
    except manual.DatesRefused as refusal:
        raise _field_problem(refusal.field, str(refusal)) from None
    except manual.SubscriptionNotFound:
        raise _subscription_not_found() from None
    except manual.SubscriptionPaused:
        raise ProblemError(
            HTTPStatus.CONFLICT,
            ProblemCode.SUBSCRIPTION_PAUSED,
            "This channel is paused. Resume it on the Channels page to check it.",
        ) from None
    except manual.NothingToCheck:
        raise ProblemError(
            HTTPStatus.CONFLICT,
            ProblemCode.NO_CHANNELS_TO_CHECK,
            "You follow no channels that are switched on. Follow or resume one first.",
        ) from None
    except manual.TooManyManualSyncs as refusal:
        minutes = math.ceil(refusal.retry_after_seconds / 60)
        raise ProblemError(
            HTTPStatus.TOO_MANY_REQUESTS,
            ProblemCode.TOO_MANY_SYNCS,
            f"You have asked for {settings.manual_syncs_per_hour} checks in the last hour. "
            f"Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
            headers={"Retry-After": str(refusal.retry_after_seconds)},
        ) from None
    found = await progress.get_request(session, user.id, request_id)
    return AcceptedSyncRequest(
        **SyncRequestResponse.of(found).model_dump(), already_requested=not is_new
    )


@router.get("/sync-requests")
async def list_sync_requests(
    user: CurrentUser,
    session: DatabaseSession,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> SyncRequestList:
    """The user's checks, newest first: first syncs, scheduled checks and checks asked for."""
    try:
        after = decode_cursor(cursor) if cursor is not None else None
    except InvalidCursor:
        raise ProblemError(
            HTTPStatus.BAD_REQUEST,
            ProblemCode.BAD_REQUEST,
            "This place in the list is not valid. Load the list again from the start.",
        ) from None
    # One more than a page, to learn whether another page follows.
    requests = await progress.list_requests(session, user.id, limit + 1, after)
    page = requests[:limit]
    next_cursor = None
    if len(requests) > limit:
        last = page[-1].request
        next_cursor = encode_cursor(ListPosition(last.created_at, last.id))
    return SyncRequestList(
        items=[SyncRequestResponse.of(found) for found in page], next_cursor=next_cursor
    )


@router.get("/sync-requests/{request_id}")
async def read_sync_request(
    request_id: str, user: CurrentUser, session: DatabaseSession
) -> SyncRequestResponse:
    parsed_id = parse_resource_id(request_id)
    if parsed_id is None:
        raise _request_not_found()
    try:
        found = await progress.get_request(session, user.id, parsed_id)
    except progress.SyncRequestNotFound:
        raise _request_not_found() from None
    return SyncRequestResponse.of(found)


def _schedule_response(
    schedule: schedules.UserSchedule, timezone: ZoneInfo, user: User, settings: AppSettings
) -> ScheduleResponse:
    return ScheduleResponse.of(
        schedule,
        timezone.key,
        user.timezone is None,
        settings.schedule_min_interval_minutes,
        settings.sync_max_days,
    )


def _field_problem(field: str, message: str) -> ProblemError:
    return ProblemError(
        HTTPStatus.UNPROCESSABLE_CONTENT,
        ProblemCode.VALIDATION_FAILED,
        message,
        errors=[FieldError(field=f"body.{field}", message=message)],
    )


def _request_not_found() -> ProblemError:
    """The one answer for a request that is missing, someone else's, or not an ID."""
    return ProblemError(HTTPStatus.NOT_FOUND, ProblemCode.NOT_FOUND, "There is no such check.")


def _subscription_not_found() -> ProblemError:
    """The same answer as the subscription routes give for a subscription that is not the user's."""
    return ProblemError(
        HTTPStatus.NOT_FOUND, ProblemCode.NOT_FOUND, "You do not follow a channel with this ID."
    )
