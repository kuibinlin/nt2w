"""Following channels: the user's own subscriptions (spec section 11).

Every route takes the signed-in user from the session; a subscription that is
someone else's is answered exactly as one that does not exist.
"""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from n2watch.accounts.preferences import user_timezone
from n2watch.accounts.sessions import CurrentUser
from n2watch.channels import service
from n2watch.channels.links import InvalidChannelLink
from n2watch.channels.schemas import (
    NewSubscription,
    SubscriptionList,
    SubscriptionResponse,
    SubscriptionUpdate,
)
from n2watch.channels.youtube import ChannelNotFound, ChannelResolver, YouTubeUnavailable
from n2watch.core.dependencies import AppSettings, DatabaseSession
from n2watch.core.ids import parse_resource_id
from n2watch.core.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    InvalidCursor,
    ListPosition,
    decode_cursor,
    encode_cursor,
)
from n2watch.core.problems import ProblemCode, ProblemError

router = APIRouter(tags=["subscriptions"])


def _channel_resolver(request: Request) -> ChannelResolver:
    resolver: ChannelResolver = request.app.state.channel_resolver
    return resolver


@router.get("/subscriptions")
async def list_subscriptions(
    user: CurrentUser,
    session: DatabaseSession,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> SubscriptionList:
    try:
        after = decode_cursor(cursor) if cursor is not None else None
    except InvalidCursor:
        raise ProblemError(
            HTTPStatus.BAD_REQUEST,
            ProblemCode.BAD_REQUEST,
            "This place in the list is not valid. Load the list again from the start.",
        ) from None
    # One more than a page, to learn whether another page follows.
    subscriptions = await service.list_subscriptions(session, user.id, limit + 1, after)
    page = subscriptions[:limit]
    next_cursor = None
    if len(subscriptions) > limit:
        last = page[-1]
        next_cursor = encode_cursor(ListPosition(last.created_at, last.id))
    return SubscriptionList(
        items=[SubscriptionResponse.of(subscription) for subscription in page],
        next_cursor=next_cursor,
    )


@router.post("/subscriptions", status_code=HTTPStatus.CREATED)
async def follow_channel(
    body: NewSubscription,
    user: CurrentUser,
    session: DatabaseSession,
    resolver: Annotated[ChannelResolver, Depends(_channel_resolver)],
    settings: AppSettings,
) -> SubscriptionResponse:
    try:
        subscription = await service.follow_channel(
            session,
            resolver,
            user.id,
            body.channel,
            user_timezone(user, settings.default_timezone),
        )
    except InvalidChannelLink as refusal:
        raise ProblemError(
            HTTPStatus.UNPROCESSABLE_CONTENT, ProblemCode.INVALID_CHANNEL_LINK, str(refusal)
        ) from None
    except ChannelNotFound:
        raise ProblemError(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            ProblemCode.CHANNEL_NOT_FOUND,
            "YouTube has no channel at that address. Check the link and try again.",
        ) from None
    except YouTubeUnavailable:
        raise ProblemError(
            HTTPStatus.BAD_GATEWAY,
            ProblemCode.YOUTUBE_UNAVAILABLE,
            "YouTube could not be asked about this channel just now. Try again in a few "
            "minutes, or paste the channel's link that contains its ID (/channel/UC…).",
        ) from None
    except service.AlreadySubscribed:
        raise ProblemError(
            HTTPStatus.CONFLICT, ProblemCode.ALREADY_SUBSCRIBED, "You already follow this channel."
        ) from None
    return SubscriptionResponse.of(subscription)


@router.patch("/subscriptions/{subscription_id}")
async def update_subscription(
    subscription_id: str,
    change: SubscriptionUpdate,
    user: CurrentUser,
    session: DatabaseSession,
    settings: AppSettings,
) -> SubscriptionResponse:
    parsed_id = parse_resource_id(subscription_id)
    if parsed_id is None:
        raise _not_found()
    try:
        subscription = await service.set_subscription_enabled(
            session,
            user.id,
            parsed_id,
            change.enabled,
            user_timezone(user, settings.default_timezone),
        )
    except service.SubscriptionNotFound:
        raise _not_found() from None
    return SubscriptionResponse.of(subscription)


@router.delete("/subscriptions/{subscription_id}", status_code=HTTPStatus.NO_CONTENT)
async def remove_subscription(
    subscription_id: str, user: CurrentUser, session: DatabaseSession
) -> None:
    parsed_id = parse_resource_id(subscription_id)
    if parsed_id is None:
        raise _not_found()
    try:
        await service.remove_subscription(session, user.id, parsed_id)
    except service.SubscriptionNotFound:
        raise _not_found() from None


def _not_found() -> ProblemError:
    """The one answer for a subscription that is missing, someone else's, or not an ID."""
    return ProblemError(
        HTTPStatus.NOT_FOUND, ProblemCode.NOT_FOUND, "You do not follow a channel with this ID."
    )
