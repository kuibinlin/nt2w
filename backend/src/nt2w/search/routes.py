"""Searching the transcripts, titles and summaries of the videos the signed-in user may see (spec section 11)."""

from datetime import date
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from nt2w.accounts.sessions import CurrentUser
from nt2w.accounts.timezones import user_timezone
from nt2w.core.client_limits import LimitedRequest, refuse_past_limit
from nt2w.core.dependencies import AppSettings, DatabaseSession
from nt2w.core.pagination import (
    InvalidCursor,
    ListPosition,
    decode_cursor,
    encode_cursor,
)
from nt2w.core.problems import ProblemCode, ProblemError
from nt2w.search import service
from nt2w.search.schemas import SearchResults, SearchVideo

router = APIRouter(tags=["search"])

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 50
"""Smaller than other lists': each video carries its places and their text."""

EARLIEST_DATE = date(2005, 1, 1)
"""YouTube has no videos from before 2005."""
LATEST_DATE = date(9000, 1, 1)
"""Far beyond any publication, and far enough from the calendar's end that a day can be added."""

YOUTUBE_CHANNEL_ID = r"^[A-Za-z0-9_-]{1,64}$"


async def _count_search(request: Request, user: CurrentUser, settings: AppSettings) -> None:
    """Count searches per account, once signed in, so that no one else's requests use them up (ADR-0020)."""
    await refuse_past_limit(request, settings, LimitedRequest.SEARCH, f"account:{user.id}")


@router.get("/search", dependencies=[Depends(_count_search)])
async def search(
    user: CurrentUser,
    session: DatabaseSession,
    settings: AppSettings,
    q: Annotated[str, Query(description="A word or phrase, matched literally.")],
    channel: Annotated[
        str | None,
        Query(description="A followed channel's YouTube ID.", pattern=YOUTUBE_CHANNEL_ID),
    ] = None,
    published_from: Annotated[
        date | None, Query(alias="from", ge=EARLIEST_DATE, le=LATEST_DATE)
    ] = None,
    published_to: Annotated[
        date | None, Query(alias="to", ge=EARLIEST_DATE, le=LATEST_DATE)
    ] = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> SearchResults:
    try:
        text = service.search_text(q)
    except service.EmptySearch:
        raise _refused("Type a word or phrase to search for.") from None
    except service.SearchTooLong:
        raise _refused(
            f"Search for at most {service.MAX_QUERY_CHARACTERS} characters: a shorter phrase "
            "finds the same places."
        ) from None
    except service.UnsearchableCharacter:
        raise _refused("The search holds a character that no text contains.") from None
    if published_from and published_to and published_from > published_to:
        raise _refused("The start date is after the end date.")
    try:
        after = decode_cursor(cursor) if cursor is not None else None
    except InvalidCursor:
        raise ProblemError(
            HTTPStatus.BAD_REQUEST,
            ProblemCode.BAD_REQUEST,
            "This place in the results is not valid. Search again from the start.",
        ) from None

    try:
        # One more than a page, to learn whether another page follows.
        videos = await service.find_videos(
            session,
            user.id,
            service.Search(text, channel, published_from, published_to),
            user_timezone(user, settings.default_timezone),
            limit + 1,
            after,
            settings.search_timeout_ms,
        )
    except service.SearchTimedOut:
        raise ProblemError(
            HTTPStatus.SERVICE_UNAVAILABLE,
            ProblemCode.SEARCH_TIMED_OUT,
            "Try a longer phrase, or narrow it to one channel or a few dates.",
        ) from None

    page = videos[:limit]
    next_cursor = None
    if len(videos) > limit:
        last = page[-1]
        next_cursor = encode_cursor(ListPosition(last.publication_time, last.id))
    return SearchResults(
        query=text,
        videos=[SearchVideo.of(video, user.lead_in_seconds) for video in page],
        next_cursor=next_cursor,
    )


def _refused(detail: str) -> ProblemError:
    return ProblemError(HTTPStatus.UNPROCESSABLE_CONTENT, ProblemCode.VALIDATION_FAILED, detail)
