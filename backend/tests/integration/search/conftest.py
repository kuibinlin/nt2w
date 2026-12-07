"""A small library of channels, videos, transcripts and summaries to search, on a migrated database of the test's own.

The searching user follows every channel added (the access rule's own tests
are in test_search_access.py, on WI-018's two-user library). The text is
synthetic. Segments are ten seconds apart, the first at 0 ms.
"""

import asyncio
import itertools
import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import SecretStr
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from n2watch.accounts.tables import User, UserRole, UserStatus
from n2watch.channels.tables import Channel, Subscription
from n2watch.core.database import create_database_engine
from n2watch.core.pagination import ListPosition
from n2watch.core.settings import Settings
from n2watch.search.service import Search, VideoResult, find_videos, search_text
from n2watch.summaries.tables import Summary
from n2watch.transcription.segments import Segment
from n2watch.videos.tables import PublicationPrecision, Video
from n2watch.videos.transcripts import Transcript, store_transcript

SEGMENT_MS = 10_000
TIMEZONE = ZoneInfo("Asia/Singapore")
_video_numbers = itertools.count()


@asynccontextmanager
async def database(database_url: str) -> AsyncIterator[AsyncEngine]:
    """An engine for one piece of work, in the running event loop."""
    engine = create_database_engine(Settings(database_url=SecretStr(database_url)))
    try:
        yield engine
    finally:
        await engine.dispose()


@dataclass
class Library:
    """The test's database, and the user who searches it."""

    database_url: str
    user_id: uuid.UUID

    async def add_channel(self, name: str = "A channel") -> uuid.UUID:
        """A channel the searching user follows."""
        youtube_channel_id = "UC" + uuid.uuid4().hex[:22]
        async with database(self.database_url) as engine, engine.begin() as connection:
            channel_id: uuid.UUID | None = await connection.scalar(
                insert(Channel)
                .values(id=uuid.uuid4(), youtube_channel_id=youtube_channel_id, name=name)
                .returning(Channel.id)
            )
            await connection.execute(
                insert(Subscription).values(
                    id=uuid.uuid4(), user_id=self.user_id, channel_id=channel_id
                )
            )
        assert channel_id is not None
        return channel_id

    async def add_video(
        self,
        channel_id: uuid.UUID,
        *,
        transcript: Sequence[str] | None = None,
        title: str | None = "A video",
        summary: str | None = None,
        published_at: datetime | None = datetime(2026, 12, 7, 12, 0, tzinfo=UTC),
        publication_date: date | None = None,
        language: str = "en",
    ) -> uuid.UUID:
        """A video; with a transcript, its segments are stored as the transcription stage stores them."""
        youtube_video_id = f"v{next(_video_numbers):010d}"
        exact = published_at is not None
        async with (
            database(self.database_url) as engine,
            AsyncSession(engine) as session,
            session.begin(),
        ):
            video_id: uuid.UUID | None = await session.scalar(
                insert(Video)
                .values(
                    id=uuid.uuid4(),
                    youtube_video_id=youtube_video_id,
                    channel_id=channel_id,
                    title=title,
                    youtube_url=f"https://www.youtube.com/watch?v={youtube_video_id}",
                    published_at=published_at,
                    publication_date=(
                        published_at.date() if published_at is not None else publication_date
                    ),
                    publication_precision=(
                        PublicationPrecision.EXACT if exact else PublicationPrecision.DATE
                    ),
                )
                .returning(Video.id)
            )
            assert video_id is not None
            if transcript is not None:
                segments = tuple(
                    Segment(text, index * SEGMENT_MS, index * SEGMENT_MS + SEGMENT_MS - 1000, ())
                    for index, text in enumerate(transcript)
                )
                await store_transcript(
                    session,
                    video_id,
                    Transcript(language, segments, False, "test-asr", "test-aligner"),
                )
            if summary is not None:
                await session.execute(
                    insert(Summary).values(
                        id=uuid.uuid4(),
                        video_id=video_id,
                        language=language,
                        configuration_key="test",
                        summary_text=summary,
                    )
                )
        return video_id

    async def search(
        self,
        typed: str,
        *,
        channel: str | None = None,
        published_from: date | None = None,
        published_to: date | None = None,
        limit: int = 20,
        after: ListPosition | None = None,
        timeout_ms: int = 10_000,
    ) -> list[VideoResult]:
        async with (
            database(self.database_url) as engine,
            AsyncSession(engine, expire_on_commit=False) as session,
        ):
            return await find_videos(
                session,
                self.user_id,
                Search(search_text(typed), channel, published_from, published_to),
                TIMEZONE,
                limit,
                after,
                timeout_ms,
            )


@pytest.fixture
def library(migrated_database_url: str) -> Library:
    """A library searched by an active user of its own, who is not signed in to any API."""

    async def add_user() -> uuid.UUID:
        async with database(migrated_database_url) as engine, engine.begin() as connection:
            user_id: uuid.UUID | None = await connection.scalar(
                insert(User)
                .values(
                    username="searcher",
                    email="searcher@example.org",
                    password_hash="not a hash: this user never signs in",
                    role=UserRole.USER,
                    status=UserStatus.ACTIVE,
                )
                .returning(User.id)
            )
        assert user_id is not None
        return user_id

    return Library(migrated_database_url, asyncio.run(add_user()))
