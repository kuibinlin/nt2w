"""Following channels: the user's own subscriptions (spec section 11).

Every route takes the signed-in user from the session; a subscription that is
someone else's is answered exactly as one that does not exist.
"""

import math
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from nt2w.accounts.sessions import CurrentUser
from nt2w.accounts.timezones import user_timezone
from nt2w.channels import service
from nt2w.channels.links import InvalidChannelLink
from nt2w.channels.schemas import (
    NewSubscription,
    SubscriptionList,
    SubscriptionResponse,
    SubscriptionUpdate,
)
from nt2w.channels.youtube import ChannelNotFound, ChannelResolver, YouTubeUnavailable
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
from nt2w.core.problems import ProblemCode, ProblemError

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
            channel_limit=settings.channels_per_user,
            follows_per_hour=settings.follows_per_hour,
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
    except service.ChannelLimitReached as refusal:
        # Nothing to wait for, unlike a rate limit: 409, not 429.
        raise ProblemError(
            HTTPStatus.CONFLICT,
            ProblemCode.CHANNEL_LIMIT_REACHED,
            f"You follow {refusal.channel_limit} channels, the most one person may follow "
            "here. Remove one you no longer need to follow another.",
        ) from None
    except service.TooManyFollows as refusal:
        raise _too_many_follows(refusal, settings.follows_per_hour) from None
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
            follows_per_hour=settings.follows_per_hour,
        )
    except service.SubscriptionNotFound:
        raise _not_found() from None
    except service.TooManyFollows as refusal:
        raise _too_many_follows(refusal, settings.follows_per_hour) from None
    return SubscriptionResponse.of(subscription)


@router.post("/subscriptions/{subscription_id}/first-sync")
async def restart_failed_first_sync(
    subscription_id: str, user: CurrentUser, session: DatabaseSession, settings: AppSettings
) -> SubscriptionResponse:
    """Start a failed first sync again; for any other subscription of the user's, change nothing."""
    parsed_id = parse_resource_id(subscription_id)
    if parsed_id is None:
        raise _not_found()
    try:
        subscription = await service.restart_failed_first_sync(
            session,
            user.id,
            parsed_id,
            user_timezone(user, settings.default_timezone),
            follows_per_hour=settings.follows_per_hour,
        )
    except service.SubscriptionNotFound:
        raise _not_found() from None
    except service.TooManyFollows as refusal:
        raise _too_many_follows(refusal, settings.follows_per_hour) from None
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


def _too_many_follows(refusal: service.TooManyFollows, follows_per_hour: int) -> ProblemError:
    """The one refusal for following, resuming and restarting: all three start a first sync."""
    minutes = math.ceil(refusal.retry_after_seconds / 60)
    return ProblemError(
        HTTPStatus.TOO_MANY_REQUESTS,
        ProblemCode.TOO_MANY_FOLLOWS,
        f"You have reached the limit of {follows_per_hour} channels followed, resumed or "
        f"retried in an hour. Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
        headers={"Retry-After": str(refusal.retry_after_seconds)},
    )
