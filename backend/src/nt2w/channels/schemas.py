"""Request and response bodies of the subscription routes.

Channels are named by their YouTube ID (ADR-0002); their own row ID stays
inside the API. Nothing here says who else follows a channel.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from nt2w.channels.links import channel_url
from nt2w.channels.tables import Subscription


class NewSubscription(BaseModel):
    channel: str = Field(min_length=1, description="A channel link, a handle (@name) or an ID.")


class SubscriptionUpdate(BaseModel):
    enabled: bool


class ChannelResponse(BaseModel):
    youtube_channel_id: str
    name: str | None
    youtube_url: str


class SubscriptionResponse(BaseModel):
    id: uuid.UUID
    enabled: bool
    created_at: datetime
    initial_sync_completed_at: datetime | None
    first_sync_failed: bool
    """The first sync failed and nothing is trying it again; `POST …/first-sync` does."""
    channel: ChannelResponse

    @classmethod
    def of(cls, subscription: Subscription) -> SubscriptionResponse:
        channel = subscription.channel
        return cls(
            id=subscription.id,
            enabled=subscription.enabled,
            created_at=subscription.created_at,
            initial_sync_completed_at=subscription.initial_sync_completed_at,
            first_sync_failed=subscription.first_sync_failed,
            channel=ChannelResponse(
                youtube_channel_id=channel.youtube_channel_id,
                name=channel.name,
                youtube_url=channel_url(channel.youtube_channel_id),
            ),
        )


class SubscriptionList(BaseModel):
    items: list[SubscriptionResponse]
    next_cursor: str | None
    """Pass it as `cursor` for the next page; null on the last page."""
