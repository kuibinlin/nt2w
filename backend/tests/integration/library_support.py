"""Shared content seen by two users: the data behind every cross-user test of videos (FR-02).

`two_user_library` (a fixture in conftest.py) gives the two signed-in users of
`two_users` a small library:

| Channel              | first     | second    | Videos                                                   |
|----------------------|-----------|-----------|----------------------------------------------------------|
| `SHARED_CHANNEL`     | follows   | follows   | `shared` (ready, English), `shared_processing` (queued)  |
| `FIRSTS_CHANNEL`     | follows   | -         | `firsts` (ready, Chinese), `firsts_failed` (failed)      |
| `SECONDS_CHANNEL`    | -         | follows   | `seconds` (ready, English)                               |
| `UNFOLLOWED_CHANNEL` | -         | -         | `unfollowed` (ready, English)                            |

"Ready" means a complete transcript and a summary. Every video was published
in the last two days, newest first in the order of `ALL_VIDEOS`. Tests pause or
remove a subscription through the API with the IDs in `subscriptions`.

`assert_answered_as_missing` checks the rule every resource keeps: what is not
the user's is answered exactly as what does not exist.
"""

import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

import httpx2
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.channels.tables import Channel, Subscription
from nt2w.core.database import create_database_engine
from nt2w.core.settings import Settings
from nt2w.jobs.tables import JobStage, JobStatus, ProcessingJob
from nt2w.summaries.tables import Summary
from nt2w.transcription.reconciliation import TimedToken
from nt2w.transcription.segments import Segment
from nt2w.videos.tables import PublicationPrecision, Video
from nt2w.videos.transcripts import Transcript, store_transcript

if TYPE_CHECKING:
    from tests.integration.conftest import SignedInUser

# Made-up YouTube IDs in YouTube's formats.
SHARED_CHANNEL = "UCsharedchannel000000000"
FIRSTS_CHANNEL = "UCfirstschannel000000000"
SECONDS_CHANNEL = "UCsecondschannel00000000"
UNFOLLOWED_CHANNEL = "UCunfollowedchannel00000"

ENGLISH_SEGMENTS = (
    ("Singapore has invested heavily in AI.", 154_400, 159_800),
    ("Many Singaporean companies are adopting AI.", 159_800, 165_500),
)
CHINESE_SEGMENTS = (
    ("新加坡在人工智能上投入很多。", 2_000, 5_000),
    ("很多公司正在使用它。", 5_000, 8_000),
)


@dataclass(frozen=True)
class SeededVideo:
    youtube_video_id: str
    channel: str
    state: str  # "ready", "queued", "failed" or "no_speech"
    language: str


SHARED = SeededVideo("sharedReady", SHARED_CHANNEL, "ready", "en")
SHARED_PROCESSING = SeededVideo("sharedQueue", SHARED_CHANNEL, "queued", "en")
FIRSTS = SeededVideo("firstsReady", FIRSTS_CHANNEL, "ready", "zh")
FIRSTS_FAILED = SeededVideo("firstFailed", FIRSTS_CHANNEL, "failed", "en")
SECONDS = SeededVideo("secondReady", SECONDS_CHANNEL, "ready", "en")
UNFOLLOWED = SeededVideo("unfollowed1", UNFOLLOWED_CHANNEL, "ready", "en")

# Newest first: each was published an hour before the one ahead of it.
ALL_VIDEOS = (SHARED, SHARED_PROCESSING, FIRSTS, FIRSTS_FAILED, SECONDS, UNFOLLOWED)

# What each user may see, in the order the lists show it.
FIRST_SEES = [
    video.youtube_video_id for video in (SHARED, SHARED_PROCESSING, FIRSTS, FIRSTS_FAILED)
]
SECOND_SEES = [video.youtube_video_id for video in (SHARED, SHARED_PROCESSING, SECONDS)]

# A video ID that names no video at all.
MISSING_VIDEO = "missingVid0"


@dataclass(frozen=True)
class TwoUserLibrary:
    first: SignedInUser
    second: SignedInUser
    subscriptions: dict[tuple[str, str], uuid.UUID]
    """Subscription IDs by (username, YouTube channel ID)."""
    published_at: dict[str, datetime]
    """When each video was published, by YouTube video ID."""

    def subscription(self, user: SignedInUser, channel: str) -> uuid.UUID:
        return self.subscriptions[(user.username, channel)]


def build_two_user_library(
    settings: Settings, first: SignedInUser, second: SignedInUser
) -> TwoUserLibrary:
    """Write the library above into the test's database, and return what the tests need of it."""
    follows = {
        first: (SHARED_CHANNEL, FIRSTS_CHANNEL),
        second: (SHARED_CHANNEL, SECONDS_CHANNEL),
    }
    newest = datetime.now(UTC) - timedelta(hours=1)
    published_at = {
        video.youtube_video_id: newest - timedelta(hours=position)
        for position, video in enumerate(ALL_VIDEOS)
    }

    async def fill() -> dict[tuple[str, str], uuid.UUID]:
        engine = create_database_engine(settings)
        try:
            async with AsyncSession(engine) as session, session.begin():
                channel_ids = {
                    youtube_channel_id: await add_channel(session, youtube_channel_id)
                    for youtube_channel_id in (
                        SHARED_CHANNEL,
                        FIRSTS_CHANNEL,
                        SECONDS_CHANNEL,
                        UNFOLLOWED_CHANNEL,
                    )
                }
                subscriptions = {
                    (user.username, channel): await add_subscription(
                        session, user.id, channel_ids[channel]
                    )
                    for user, channels in follows.items()
                    for channel in channels
                }
                for video in ALL_VIDEOS:
                    await add_video(
                        session,
                        channel_ids[video.channel],
                        video,
                        published_at[video.youtube_video_id],
                    )
                return subscriptions
        finally:
            await engine.dispose()

    return TwoUserLibrary(first, second, asyncio.run(fill()), published_at)


async def add_channel(session: AsyncSession, youtube_channel_id: str) -> uuid.UUID:
    channel_id: uuid.UUID | None = await session.scalar(
        insert(Channel)
        .values(youtube_channel_id=youtube_channel_id, name=f"Channel {youtube_channel_id[2:8]}")
        .returning(Channel.id)
    )
    assert channel_id is not None
    return channel_id


async def add_subscription(
    session: AsyncSession, user_id: uuid.UUID, channel_id: uuid.UUID
) -> uuid.UUID:
    """A subscription whose first sync is done, written straight to the table: no sync is queued."""
    subscription_id: uuid.UUID | None = await session.scalar(
        insert(Subscription)
        .values(user_id=user_id, channel_id=channel_id, initial_sync_completed_at=datetime.now(UTC))
        .returning(Subscription.id)
    )
    assert subscription_id is not None
    return subscription_id


async def add_video(
    session: AsyncSession,
    channel_id: uuid.UUID,
    video: SeededVideo,
    published: datetime | date,
) -> uuid.UUID:
    """A video in its state: ready (transcript and summary), queued or failed (a job, no transcript), or no_speech.

    A no_speech video has a complete transcript with no segment, as audio with
    no speech in it gives (spec §19.6), and no summary.

    It was published at `published`, or on that date when no time is known (ADR-0011).
    """
    exact = isinstance(published, datetime)
    video_id: uuid.UUID | None = await session.scalar(
        insert(Video)
        .values(
            youtube_video_id=video.youtube_video_id,
            channel_id=channel_id,
            title=f"Video {video.youtube_video_id}",
            youtube_url=f"https://www.youtube.com/watch?v={video.youtube_video_id}",
            published_at=published if exact else None,
            publication_date=published.date() if isinstance(published, datetime) else published,
            publication_precision=PublicationPrecision.EXACT
            if exact
            else PublicationPrecision.DATE,
            duration_seconds=600,
        )
        .returning(Video.id)
    )
    assert video_id is not None
    if video.state == "ready":
        await add_transcript(session, video_id, video.language)
        await add_summary(
            session, video_id, video.language, f"Summary of {video.youtube_video_id}."
        )
        await add_job(session, video_id, JobStatus.SUCCEEDED)
    elif video.state == "no_speech":
        await store_transcript(
            session, video_id, Transcript(None, (), False, "test-asr", "test-aligner")
        )
        await add_job(session, video_id, JobStatus.SUCCEEDED)
    else:
        status = JobStatus.FAILED if video.state == "failed" else JobStatus.QUEUED
        await add_job(session, video_id, status)
    return video_id


def add_videos(settings: Settings, videos: list[tuple[SeededVideo, datetime | date]]) -> None:
    """More videos, each published at a time or on a date, on the library's channels."""

    async def add() -> None:
        engine = create_database_engine(settings)
        try:
            async with AsyncSession(engine) as session, session.begin():
                for video, published in videos:
                    channel_id = await session.scalar(
                        select(Channel.id).where(Channel.youtube_channel_id == video.channel)
                    )
                    assert channel_id is not None
                    await add_video(session, channel_id, video, published)
        finally:
            await engine.dispose()

    asyncio.run(add())


async def add_transcript(session: AsyncSession, video_id: uuid.UUID, language: str) -> None:
    timed = ENGLISH_SEGMENTS if language == "en" else CHINESE_SEGMENTS
    await store_transcript(
        session,
        video_id,
        Transcript(
            language=language,
            segments=tuple(
                Segment(text, start_ms, end_ms, (TimedToken(text, start_ms, end_ms),))
                for text, start_ms, end_ms in timed
            ),
            truncated=False,
            asr_model="test-asr",
            aligner_model="test-aligner",
        ),
    )


async def add_summary(
    session: AsyncSession,
    video_id: uuid.UUID,
    language: str,
    text: str,
    configuration_key: str = "test-configuration",
) -> None:
    await session.execute(
        insert(Summary).values(
            video_id=video_id,
            language=language,
            configuration_key=configuration_key,
            summary_text=text,
        )
    )


async def add_job(session: AsyncSession, video_id: uuid.UUID, status: JobStatus) -> None:
    """The video's `process_video` job, in the given state."""
    await session.execute(
        insert(ProcessingJob).values(
            job_key=f"process_video:{video_id}",
            stage=JobStage.PROCESS_VIDEO,
            status=status,
            video_id=video_id,
            last_error="PermanentJobError: download refused: /tmp/jobs/secret-path"
            if status == JobStatus.FAILED
            else None,
        )
    )


async def video_row_id(session: AsyncSession, youtube_video_id: str) -> uuid.UUID:
    video_id: uuid.UUID | None = await session.scalar(
        select(Video.id).where(Video.youtube_video_id == youtube_video_id)
    )
    assert video_id is not None
    return video_id


def without_request_id(response: httpx2.Response) -> dict[str, object]:
    body: dict[str, object] = response.json()
    body.pop("request_id", None)
    return body


def assert_answered_as_missing(
    user: SignedInUser, path: str, missing_path: str, method: str = "GET", **options: Any
) -> None:
    """The user's request for `path` is answered exactly as one for `missing_path`, which names nothing.

    Status, content type and body (apart from the request ID) are compared, so
    that nothing in the answer tells "not yours" from "does not exist".
    """
    answer = user.request(method, path, **options)
    missing = user.request(method, missing_path, **options)
    assert answer.status_code == missing.status_code == HTTPStatus.NOT_FOUND, answer.text
    assert answer.headers["content-type"] == missing.headers["content-type"]
    assert without_request_id(answer) == without_request_id(missing)
