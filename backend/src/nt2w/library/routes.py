"""The feed, the videos list, a video and its transcript, for the signed-in user (spec section 11).

A video is named by its YouTube ID. One the user may not see, and an ID that
is malformed, are answered exactly as a video that does not exist.
"""

from datetime import UTC, date, datetime
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Query

from nt2w.accounts.sessions import CurrentUser
from nt2w.accounts.timezones import user_timezone
from nt2w.core.dependencies import AppSettings, DatabaseSession
from nt2w.core.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    InvalidCursor,
    ListPosition,
    decode_cursor,
    encode_cursor,
)
from nt2w.core.problems import ProblemCode, ProblemError
from nt2w.download.video_ids import is_video_id
from nt2w.library import service
from nt2w.library.schemas import TranscriptResponse, VideoDetails, VideoList, VideoResponse
from nt2w.videos.publication import EARLIEST_DATE, LATEST_DATE

router = APIRouter(tags=["videos"])

PageSize = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]


@router.get("/feed")
async def read_feed(
    user: CurrentUser,
    session: DatabaseSession,
    cursor: str | None = None,
    limit: PageSize = DEFAULT_PAGE_SIZE,
) -> VideoList:
    """The videos of the last seven days from the channels the user follows, newest first."""
    # One more than a page, to learn whether another page follows.
    videos = await service.list_feed(
        session, user.id, datetime.now(UTC), limit + 1, _position(cursor)
    )
    return _page(videos, limit)


@router.get("/videos")
async def list_videos(
    user: CurrentUser,
    session: DatabaseSession,
    settings: AppSettings,
    cursor: str | None = None,
    limit: PageSize = DEFAULT_PAGE_SIZE,
    channel: Annotated[
        str | None, Query(description="Only this channel's videos (its YouTube ID).")
    ] = None,
    published_from: Annotated[
        date | None,
        Query(
            alias="from",
            ge=EARLIEST_DATE,
            le=LATEST_DATE,
            description="Only videos published on this date or later, in the user's time zone.",
        ),
    ] = None,
    published_to: Annotated[
        date | None,
        Query(
            alias="to",
            ge=EARLIEST_DATE,
            le=LATEST_DATE,
            description="Only videos published on this date or earlier, in the user's time zone.",
        ),
    ] = None,
) -> VideoList:
    """All the videos of the channels the user follows, newest first, narrowed by channel and dates."""
    if published_from and published_to and published_from > published_to:
        raise ProblemError(
            HTTPStatus.UNPROCESSABLE_CONTENT,
            ProblemCode.VALIDATION_FAILED,
            "The start date is after the end date.",
        )
    dates = service.ChosenDates(
        published_from, published_to, user_timezone(user, settings.default_timezone)
    )
    videos = await service.list_videos(
        session, user.id, limit + 1, _position(cursor), channel, dates
    )
    return _page(videos, limit)


@router.get("/videos/{youtube_video_id}")
async def read_video(
    youtube_video_id: str, user: CurrentUser, session: DatabaseSession
) -> VideoDetails:
    if not is_video_id(youtube_video_id):
        raise _not_found()
    try:
        video = await service.read_video(session, user.id, youtube_video_id)
    except service.VideoNotFound:
        raise _not_found() from None
    return VideoDetails.of(video)


@router.get("/videos/{youtube_video_id}/transcript")
async def read_transcript(
    youtube_video_id: str, user: CurrentUser, session: DatabaseSession
) -> TranscriptResponse:
    if not is_video_id(youtube_video_id):
        raise _not_found()
    try:
        transcript = await service.read_video_transcript(session, user.id, youtube_video_id)
    except service.VideoNotFound:
        raise _not_found() from None
    return TranscriptResponse.of(transcript, user.lead_in_seconds)


def _position(cursor: str | None) -> ListPosition | None:
    if cursor is None:
        return None
    try:
        return decode_cursor(cursor)
    except InvalidCursor:
        raise ProblemError(
            HTTPStatus.BAD_REQUEST,
            ProblemCode.BAD_REQUEST,
            "This place in the list is not valid. Load the list again from the start.",
        ) from None


def _page(videos: list[service.LibraryVideo], limit: int) -> VideoList:
    page = videos[:limit]
    next_cursor = encode_cursor(page[-1].position) if len(videos) > limit else None
    return VideoList(items=[VideoResponse.of(video) for video in page], next_cursor=next_cursor)


def _not_found() -> ProblemError:
    """The one answer for a video that is missing, not the user's, or not a video ID."""
    return ProblemError(
        HTTPStatus.NOT_FOUND,
        ProblemCode.NOT_FOUND,
        "None of the channels you follow has a video with this ID.",
    )
