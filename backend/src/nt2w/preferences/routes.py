"""The signed-in user's settings: one resource, their own, with no ID in the address (spec section 11)."""

from fastapi import APIRouter

from nt2w.accounts.sessions import CurrentUser
from nt2w.accounts.tables import MAX_LEAD_IN_SECONDS, User
from nt2w.accounts.timezones import offered_timezones, user_timezone
from nt2w.core.dependencies import AppSettings, DatabaseSession
from nt2w.core.settings import Settings
from nt2w.preferences import service
from nt2w.preferences.schemas import PreferencesResponse, PreferencesUpdate

router = APIRouter(tags=["preferences"])


@router.get("/preferences")
async def read_preferences(user: CurrentUser, settings: AppSettings) -> PreferencesResponse:
    return _response(user, settings)


@router.put("/preferences")
async def save_preferences(
    change: PreferencesUpdate, user: CurrentUser, session: DatabaseSession, settings: AppSettings
) -> PreferencesResponse:
    saved = await service.save_preferences(
        session, settings, user.id, change.timezone, change.lead_in_seconds
    )
    return _response(saved, settings)


def _response(user: User, settings: Settings) -> PreferencesResponse:
    return PreferencesResponse(
        timezone=user_timezone(user, settings.default_timezone).key,
        timezone_is_default=user.timezone is None,
        lead_in_seconds=user.lead_in_seconds,
        max_lead_in_seconds=MAX_LEAD_IN_SECONDS,
        timezones=offered_timezones(),
    )
