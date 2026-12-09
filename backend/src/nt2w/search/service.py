"""Search the videos a user may see for a literal word or phrase (FR-12, FR-13, spec §17.6).

One query finds a page of matching videos: the access rule, the filters, the
order and the page are all applied in the database, so nothing about a video
the user may not see is ever read, counted or returned. A second query reads
the texts of only those videos, and `matching.py` finds every occurrence in
them.

A video matches when its transcript, its title or one of its summaries
contains the search (OD-20). The comparison is a substring test on the
normalised text (`expressions.searchable`, or the columns the database derives
with it), with `%`, `_` and `\\` escaped, so the search is never a pattern
(AC-15).
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

from psycopg.errors import QueryCanceled
from sqlalchemy import (
    ColumnElement,
    Select,
    and_,
    func,
    literal,
    or_,
    select,
    tuple_,
    union,
)
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.channels.service import video_is_visible_to
from nt2w.channels.tables import Channel
from nt2w.core.pagination import ListPosition
from nt2w.search.expressions import publication_time, searchable, shown
from nt2w.search.matching import (
    ComparableText,
    SegmentText,
    TextRun,
    TranscriptMatches,
    excerpt,
    highlight,
    transcript_matches,
)
from nt2w.summaries.tables import Summary
from nt2w.videos.tables import PublicationPrecision, TranscriptSegment, TranscriptStatus, Video

MAX_QUERY_CHARACTERS = 200

MAX_PLACES_PER_VIDEO = 20
"""Places shown for one video; every occurrence is still counted."""

TRIGRAM_CHARACTERS = 3
"""The shortest search the trigram indexes can find: pg_trgm takes no trigram from fewer characters."""

LIKE_ESCAPE = "\\"
"""The escape character of the LIKE patterns: the default, the only one pg_trgm reads when it uses an index."""


@dataclass(frozen=True)
class Search:
    """What a user asked for: the text, trimmed, and the filters."""

    text: str
    channel: str | None = None
    """A YouTube channel ID: only that channel's videos."""
    published_from: date | None = None
    """Only videos published on or after this date, in the user's timezone."""
    published_to: date | None = None
    """Only videos published on or before this date, in the user's timezone."""


@dataclass(frozen=True)
class VideoResult:
    id: uuid.UUID
    youtube_video_id: str
    youtube_url: str
    title: tuple[TextRun, ...] | None
    """With the search highlighted; None if YouTube gave no title."""
    title_matches: bool
    channel_name: str | None
    youtube_channel_id: str
    published_at: datetime | None
    publication_date: date
    publication_precision: PublicationPrecision
    publication_time: datetime
    """The position in the order of results."""
    language: str | None
    transcript_ready: bool
    """False while the video waits for its transcript: only its title and summary were searched."""
    transcript: TranscriptMatches
    summary_excerpt: tuple[TextRun, ...] | None
    """Around the search, in the newest summary that holds it; None if no summary does."""
    summary_language: str | None


class EmptySearch(ValueError):
    """The search holds nothing but whitespace."""


class SearchTooLong(ValueError):
    """The search is longer than MAX_QUERY_CHARACTERS."""


class UnsearchableCharacter(ValueError):
    """The search holds a NUL character, which no stored text can contain."""


class SearchTimedOut(Exception):
    """The search ran longer than the time it is allowed (spec §17.6: short queries are bounded)."""


def search_text(typed: str) -> str:
    """The text to search for: what was typed, without surrounding whitespace (FR-12).

    Raises:
        EmptySearch: nothing is left, so nothing is searched (no full scan for an empty query).
        SearchTooLong: the text is longer than MAX_QUERY_CHARACTERS.
        UnsearchableCharacter: the text holds a NUL, which PostgreSQL refuses in a parameter.
    """
    text = typed.strip()
    if not text:
        raise EmptySearch
    if len(text) > MAX_QUERY_CHARACTERS:
        raise SearchTooLong
    if "\x00" in text:
        raise UnsearchableCharacter
    return text


async def find_videos(
    session: AsyncSession,
    user_id: uuid.UUID,
    search: Search,
    user_timezone: ZoneInfo,
    limit: int,
    after: ListPosition | None,
    timeout_ms: int,
) -> list[VideoResult]:
    """The user's videos that contain the search, newest publication first, starting after a position.

    `search.text` must come from `search_text`.

    Raises:
        SearchTimedOut: the database took longer than `timeout_ms`; nothing is returned.
    """
    try:
        async with session.begin():
            await session.execute(
                select(func.set_config("statement_timeout", str(timeout_ms), True))
            )
            compared_query = await session.scalar(select(searchable(literal(search.text))))
            assert compared_query is not None  # a non-empty text normalises to a non-empty text
            pattern = _contains(compared_query)
            videos = (
                await session.execute(
                    _matching_videos(user_id, search, user_timezone, compared_query, limit, after)
                )
            ).all()
            segments = await _segments(
                session, user_id, [video.id for video in videos if video.has_transcript]
            )
            summaries = await _summaries(session, user_id, [video.id for video in videos], pattern)
    except OperationalError as error:
        if isinstance(error.orig, QueryCanceled):
            raise SearchTimedOut from error
        raise

    results: list[VideoResult] = []
    for video in videos:
        title = (
            ComparableText(video.shown_title, video.searchable_title)
            if video.shown_title is not None
            else None
        )
        summary = summaries.get(video.id)
        results.append(
            VideoResult(
                id=video.id,
                youtube_video_id=video.youtube_video_id,
                youtube_url=video.youtube_url,
                title=highlight(title, compared_query) if title is not None else None,
                title_matches=title is not None and compared_query in title.compared,
                channel_name=video.channel_name,
                youtube_channel_id=video.youtube_channel_id,
                published_at=video.published_at,
                publication_date=video.publication_date,
                publication_precision=video.publication_precision,
                publication_time=video.publication_time,
                language=video.language,
                transcript_ready=video.has_transcript,
                transcript=transcript_matches(
                    segments.get(video.id, []), compared_query, MAX_PLACES_PER_VIDEO
                ),
                summary_excerpt=excerpt(summary.text, compared_query) if summary else None,
                summary_language=summary.language if summary else None,
            )
        )
    return results


def _contains(compared_query: str) -> str:
    """A LIKE pattern that matches any text containing the query, with every wildcard escaped (AC-15)."""
    escaped = (
        compared_query.replace(LIKE_ESCAPE, LIKE_ESCAPE * 2)
        .replace("%", LIKE_ESCAPE + "%")
        .replace("_", LIKE_ESCAPE + "_")
    )
    return f"%{escaped}%"


def _matching_videos(
    user_id: uuid.UUID,
    search: Search,
    user_timezone: ZoneInfo,
    compared_query: str,
    limit: int,
    after: ListPosition | None,
) -> Select[*tuple[Any, ...]]:
    # The transcript and the summary are compared in their stored normalised
    # form, so that a candidate's long text is not normalised again for every search.
    pattern = _contains(compared_query)
    transcript_matches = Video.searchable_transcript.like(pattern, escape=LIKE_ESCAPE)
    title_matches = searchable(Video.title).like(pattern, escape=LIKE_ESCAPE)
    summary_matches = Summary.searchable_text.like(pattern, escape=LIKE_ESCAPE)
    if len(compared_query) >= TRIGRAM_CHARACTERS:
        # One trigram index scan per text, rather than one OR across two
        # tables, which PostgreSQL could not answer from the indexes.
        is_match: ColumnElement[bool] = Video.id.in_(
            union(
                select(Video.id).where(transcript_matches),
                select(Video.id).where(title_matches),
                select(Summary.video_id).where(summary_matches),
            )
        )
    else:
        # No index can find so short a search, so the texts are scanned: only
        # those of the videos the user may see, which PostgreSQL reaches first
        # through their channels (spec §17.6's bounded scan). Scanning the
        # whole library and keeping the user's videos afterwards took 1.3 s on
        # 30,000 videos, against 13 to 35 ms this way (WI-030).
        is_match = or_(
            transcript_matches,
            title_matches,
            select(Summary.id).where(Summary.video_id == Video.id, summary_matches).exists(),
        )
    ordered_by = publication_time()
    statement = (
        select(
            Video.id,
            Video.youtube_video_id,
            Video.youtube_url,
            shown(Video.title).label("shown_title"),
            searchable(Video.title).label("searchable_title"),
            Video.published_at,
            Video.publication_date,
            Video.publication_precision,
            Video.language,
            ordered_by.label("publication_time"),
            Channel.name.label("channel_name"),
            Channel.youtube_channel_id,
            (Video.transcript_status == TranscriptStatus.COMPLETE).label("has_transcript"),
        )
        .join(Channel, Channel.id == Video.channel_id)
        .where(is_match, video_is_visible_to(user_id, Video.channel_id))
        .order_by(ordered_by.desc(), Video.id.desc())
        .limit(limit)
    )
    if search.channel is not None:
        statement = statement.where(Channel.youtube_channel_id == search.channel)
    if search.published_from is not None:
        statement = statement.where(_published_on_or_after(search.published_from, user_timezone))
    if search.published_to is not None:
        statement = statement.where(
            ~_published_on_or_after(search.published_to + timedelta(days=1), user_timezone)
        )
    if after is not None:
        statement = statement.where(tuple_(ordered_by, Video.id) < (after.time, after.id))
    return statement


def _published_on_or_after(day: date, user_timezone: ZoneInfo) -> ColumnElement[bool]:
    """A video published on `day` or later in the user's timezone; a video known only by its date, by that date."""
    start = datetime.combine(day, time(), user_timezone).astimezone(UTC)
    return or_(
        and_(Video.published_at.is_not(None), Video.published_at >= start),
        and_(Video.published_at.is_(None), Video.publication_date >= day),
    )


async def _segments(
    session: AsyncSession, user_id: uuid.UUID, video_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[SegmentText]]:
    """Each video's segments in order, as shown and as compared, read through the access rule too."""
    if not video_ids:
        return {}
    rows = await session.execute(
        select(
            TranscriptSegment.video_id,
            TranscriptSegment.segment_index,
            TranscriptSegment.start_ms,
            TranscriptSegment.end_ms,
            shown(TranscriptSegment.text).label("shown"),
            searchable(TranscriptSegment.text).label("compared"),
        )
        .join(Video, Video.id == TranscriptSegment.video_id)
        .where(
            TranscriptSegment.video_id.in_(video_ids),
            video_is_visible_to(user_id, Video.channel_id),
        )
        .order_by(TranscriptSegment.video_id, TranscriptSegment.segment_index)
    )
    segments: dict[uuid.UUID, list[SegmentText]] = defaultdict(list)
    for row in rows:
        segments[row.video_id].append(
            SegmentText(
                row.segment_index,
                row.start_ms,
                row.end_ms,
                ComparableText(row.shown, row.compared),
            )
        )
    return segments


class _MatchingSummary(NamedTuple):
    language: str
    text: ComparableText


async def _summaries(
    session: AsyncSession, user_id: uuid.UUID, video_ids: list[uuid.UUID], pattern: str
) -> dict[uuid.UUID, _MatchingSummary]:
    """For each video, the language and text of its newest summary that contains the search.

    Read through the access rule too.
    """
    if not video_ids:
        return {}
    rows = await session.execute(
        select(
            Summary.video_id,
            Summary.language,
            shown(Summary.summary_text).label("shown"),
            Summary.searchable_text.label("compared"),
        )
        .join(Video, Video.id == Summary.video_id)
        .where(
            Summary.video_id.in_(video_ids),
            Summary.searchable_text.like(pattern, escape=LIKE_ESCAPE),
            video_is_visible_to(user_id, Video.channel_id),
        )
        .order_by(Summary.video_id, Summary.created_at.desc(), Summary.id)
    )
    summaries: dict[uuid.UUID, _MatchingSummary] = {}
    for row in rows:
        summaries.setdefault(
            row.video_id, _MatchingSummary(row.language, ComparableText(row.shown, row.compared))
        )
    return summaries
