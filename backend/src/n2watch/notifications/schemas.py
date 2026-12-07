"""Request and response bodies of the notification destination routes.

A destination's credentials go in once, in `fields`, and never come out: a
response carries only the hint.
"""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator

from n2watch.notifications.platforms import Platform
from n2watch.notifications.service import LastDelivery
from n2watch.notifications.tables import MAX_NAME_LENGTH, NotificationDestination

DestinationName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_LENGTH)
]


class NewDestination(BaseModel):
    platform: Platform
    name: DestinationName
    fields: dict[Annotated[str, Field(max_length=32)], Annotated[str, Field(max_length=2000)]] = (
        Field(
            max_length=8,
            description="Telegram: bot_token and chat_id. Google Chat and Slack: webhook_url.",
        )
    )


class DestinationUpdate(BaseModel):
    name: DestinationName | None = None
    enabled: bool | None = None

    @model_validator(mode="after")
    def _must_change_something(self) -> DestinationUpdate:
        if self.name is None and self.enabled is None:
            raise ValueError("Give a name, enabled, or both.")
        return self


class LastDeliveryResponse(BaseModel):
    sent: bool
    """True when the platform took the message."""
    at: datetime
    reason: str | None
    """Why it was not sent, for people; null when it was."""


class DestinationResponse(BaseModel):
    id: uuid.UUID
    platform: Platform
    name: str
    enabled: bool
    credential_hint: str
    created_at: datetime
    last_delivery: LastDeliveryResponse | None
    """The latest message about a video that was sent here or failed for good; null before the first."""

    @classmethod
    def of(
        cls, destination: NotificationDestination, last_delivery: LastDelivery | None = None
    ) -> DestinationResponse:
        return cls(
            id=destination.id,
            platform=destination.platform,
            name=destination.name,
            enabled=destination.enabled,
            credential_hint=destination.credential_hint,
            created_at=destination.created_at,
            last_delivery=None
            if last_delivery is None
            else LastDeliveryResponse(
                sent=last_delivery.sent, at=last_delivery.at, reason=last_delivery.reason
            ),
        )


class DestinationList(BaseModel):
    items: list[DestinationResponse]
    next_cursor: str | None
    """Pass it as `cursor` for the next page; null on the last page."""


class DestinationTestResult(BaseModel):
    sent: bool
    """True when the platform accepted the test message."""
    detail: str
    """What happened, for people: on failure, why, and whether trying again later may help."""
