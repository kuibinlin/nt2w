"""Response bodies of the retention routes."""

import uuid
from datetime import datetime

from pydantic import BaseModel


class UnreferencedChannel(BaseModel):
    id: uuid.UUID
    youtube_channel_id: str
    youtube_url: str
    name: str | None
    """As YouTube gave it; null if it was never read."""
    video_count: int
    last_followed_at: datetime | None
    """When its last follower left; null if no one ever left it."""


class UnreferencedChannelList(BaseModel):
    channels: list[UnreferencedChannel]
    """Those no one has followed for longest first."""
