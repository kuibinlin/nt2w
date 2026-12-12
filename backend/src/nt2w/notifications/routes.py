"""The user's own notification destinations, and their test message (spec section 11, FR-15).

Every route takes the signed-in user from the session; a destination that is
someone else's is answered exactly as one that does not exist.
"""

import math
from http import HTTPStatus
from typing import Annotated

import httpx2
from fastapi import APIRouter, Depends, Query, Request

from nt2w.accounts.sessions import CurrentUser
from nt2w.core.dependencies import DatabaseSession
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
from nt2w.core.sliding_window import SlidingWindowLimit
from nt2w.notifications import service
from nt2w.notifications.credentials import CredentialCipher
from nt2w.notifications.notifier import InvalidDestination, RetryableFailure, Sent
from nt2w.notifications.schemas import (
    DestinationList,
    DestinationResponse,
    DestinationTestResult,
    DestinationUpdate,
    NewDestination,
)

router = APIRouter(tags=["notification destinations"])


def _cipher(request: Request) -> CredentialCipher:
    """The cipher for credentials, or a 503 problem while the operator has set no key."""
    cipher: CredentialCipher | None = request.app.state.credential_cipher
    if cipher is None:
        raise ProblemError(
            HTTPStatus.SERVICE_UNAVAILABLE,
            ProblemCode.NOTIFICATIONS_NOT_CONFIGURED,
            "Notifications are not set up on this server yet. Ask an administrator to set "
            "its notification key.",
        )
    return cipher


def _platform_client(request: Request) -> httpx2.AsyncClient:
    client: httpx2.AsyncClient = request.app.state.platform_client
    return client


def _test_message_limit(request: Request) -> SlidingWindowLimit:
    limit: SlidingWindowLimit = request.app.state.test_message_limit
    return limit


Cipher = Annotated[CredentialCipher, Depends(_cipher)]


@router.get("/notification-destinations")
async def list_destinations(
    request: Request,
    user: CurrentUser,
    session: DatabaseSession,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> DestinationList:
    try:
        after = decode_cursor(cursor) if cursor is not None else None
    except InvalidCursor:
        raise ProblemError(
            HTTPStatus.BAD_REQUEST,
            ProblemCode.BAD_REQUEST,
            "This place in the list is not valid. Load the list again from the start.",
        ) from None
    # One more than a page, to learn whether another page follows.
    destinations = await service.list_destinations(session, user.id, limit + 1, after)
    page = destinations[:limit]
    next_cursor = None
    if len(destinations) > limit:
        last, _ = page[-1]
        next_cursor = encode_cursor(ListPosition(last.created_at, last.id))
    return DestinationList(
        items=[
            DestinationResponse.of(destination, last_delivery)
            for destination, last_delivery in page
        ],
        next_cursor=next_cursor,
        can_add=request.app.state.credential_cipher is not None,
    )


@router.post("/notification-destinations", status_code=HTTPStatus.CREATED)
async def add_destination(
    body: NewDestination, user: CurrentUser, session: DatabaseSession, cipher: Cipher
) -> DestinationResponse:
    try:
        destination = await service.add_destination(
            session, cipher, user.id, body.platform, body.name, body.fields
        )
    except InvalidDestination as refusal:
        raise ProblemError(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            ProblemCode.VALIDATION_FAILED,
            "Some fields are missing or invalid.",
            errors=[
                # "fields" is the whole object: it holds a field the platform does not use.
                FieldError(
                    field="body.fields" if name == "fields" else f"body.fields.{name}",
                    message=message,
                )
                for name, message in refusal.errors.items()
            ],
        ) from None
    return DestinationResponse.of(destination, last_delivery=None)


@router.patch("/notification-destinations/{destination_id}")
async def update_destination(
    destination_id: str, change: DestinationUpdate, user: CurrentUser, session: DatabaseSession
) -> DestinationResponse:
    parsed_id = parse_resource_id(destination_id)
    if parsed_id is None:
        raise _not_found()
    try:
        destination = await service.update_destination(
            session, user.id, parsed_id, name=change.name, enabled=change.enabled
        )
    except service.DestinationNotFound:
        raise _not_found() from None
    last_delivery = await service.last_delivery(session, user.id, parsed_id)
    return DestinationResponse.of(destination, last_delivery)


@router.delete("/notification-destinations/{destination_id}", status_code=HTTPStatus.NO_CONTENT)
async def remove_destination(
    destination_id: str, user: CurrentUser, session: DatabaseSession
) -> None:
    parsed_id = parse_resource_id(destination_id)
    if parsed_id is None:
        raise _not_found()
    try:
        await service.remove_destination(session, user.id, parsed_id)
    except service.DestinationNotFound:
        raise _not_found() from None


@router.post("/notification-destinations/{destination_id}/test")
async def send_test_message(
    destination_id: str,
    user: CurrentUser,
    session: DatabaseSession,
    cipher: Cipher,
    client: Annotated[httpx2.AsyncClient, Depends(_platform_client)],
    test_message_limit: Annotated[SlidingWindowLimit, Depends(_test_message_limit)],
) -> DestinationTestResult:
    """Send the test message now. A platform's refusal is a result (`sent: false`), not an error."""
    # Counted first, whatever the ID: the limit then says nothing about which IDs exist.
    wait_seconds = test_message_limit.admit(str(user.id))
    if wait_seconds:
        minutes = math.ceil(wait_seconds / 60)
        raise ProblemError(
            HTTPStatus.TOO_MANY_REQUESTS,
            ProblemCode.TOO_MANY_TESTS,
            f"You have sent many test messages in the last hour. Try again in {minutes} "
            f"minute{'s' if minutes != 1 else ''}.",
            headers={"Retry-After": str(wait_seconds)},
        )
    parsed_id = parse_resource_id(destination_id)
    if parsed_id is None:
        raise _not_found()
    try:
        result = await service.send_test_message(session, cipher, client, user.id, parsed_id)
    except service.DestinationNotFound:
        raise _not_found() from None
    if isinstance(result, Sent):
        return DestinationTestResult(
            sent=True, detail="Test message sent. Check that it arrived where you expect."
        )
    if isinstance(result, RetryableFailure):
        # A test is the person's to repeat; a summary's delivery is retried by NT2W.
        return DestinationTestResult(
            sent=False, detail=f"{result.reason} Try again in a few minutes."
        )
    return DestinationTestResult(sent=False, detail=result.reason)


def _not_found() -> ProblemError:
    """The one answer for a destination that is missing, someone else's, or not an ID."""
    return ProblemError(
        HTTPStatus.NOT_FOUND,
        ProblemCode.NOT_FOUND,
        "You have no notification destination with this ID.",
    )
