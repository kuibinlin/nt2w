"""Saving a user's settings, and what a new time zone changes with it."""

import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.accounts.preferences import user_timezone
from n2watch.accounts.tables import User
from n2watch.core.settings import Settings
from n2watch.scheduling.schedules import follow_new_timezone


async def save_preferences(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    timezone: str,
    lead_in_seconds: int,
) -> User:
    """Save the user's time zone and lead-in; a new zone also moves their next daily check.

    `timezone` was checked at the boundary to be one the server knows.
    Changes only the row of `user_id`, which the caller takes from the session.
    """
    async with session.begin():
        user = await session.scalar(select(User).where(User.id == user_id).with_for_update())
        assert user is not None  # the session's own user
        is_new_zone = user_timezone(user, settings.default_timezone).key != timezone
        user.timezone = timezone
        user.lead_in_seconds = lead_in_seconds
        if is_new_zone:
            await follow_new_timezone(session, settings, user_id, ZoneInfo(timezone))
    return user
