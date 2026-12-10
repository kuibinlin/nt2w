"""Measure the search's query plans on a synthetic library of representative size (WI-020, M4 slice 6).

Not a test: run by hand against an empty database that may be thrown away,

    cd backend && uv run python tests/performance/search_query_plans.py \\
        postgresql+psycopg://user:password@host:port/database

It migrates the database, fills it with synthetic channels, users,
subscriptions, videos, transcripts and summaries (English and Mandarin, with
word frequencies roughly following Zipf's law), then runs `find_videos` for a
set of searches and prints `EXPLAIN (ANALYZE, BUFFERS)` for every statement it
sends. Random choices are seeded, so two runs build the same library.
"""

import asyncio
import random
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.core.database import create_database_engine
from nt2w.core.settings import Settings
from nt2w.search.service import Search, find_videos, search_text
from nt2w.transcription.joining import join_texts

CHANNELS = 500
VIDEOS_PER_CHANNEL = 20
SEGMENTS_PER_VIDEO = 150
USERS = 100
SUBSCRIPTIONS_PER_USER = 50
PLANTED_VIDEOS = 30
"""Videos that hold each rare phrase below, some of them across a segment boundary."""

ENGLISH_FUNCTION_WORDS = [
    "the",
    "of",
    "and",
    "a",
    "to",
    "in",
    "is",
    "you",
    "that",
    "it",
    "he",
    "was",
    "for",
    "on",
    "are",
    "as",
    "with",
    "his",
    "they",
    "I",
    "at",
    "be",
    "this",
    "have",
    "from",
    "or",
    "one",
    "had",
    "by",
    "but",
    "not",
    "what",
    "all",
    "were",
    "we",
    "when",
    "your",
    "can",
    "said",
    "there",
    "use",
    "an",
    "each",
    "which",
]
SYLLABLES = [c + v for c in "bcdfghjklmnprstvwz" for v in ("a", "e", "i", "o", "u", "ai", "ou")]
HAN = (
    "的一是不了人我在有他这中大来上国个到说们为子和你地出道也时年得就那要下以生会自着去之过家"
    "学对可她里后小么心多天而能好都然没日于起还发成事只作当想看文无开手十用主行方又如前所本见经"
    "头面公同三已老从动两长知民样现分将外但身些与高意进把法此实回二理美点月明其种声全工己话儿者"
    "向情部正名定女问力机给等几很业最间新什打便位因重被走电四第门相次东政海口使教西再平真听世气"
)
RARE_ENGLISH = "zebra crossing"
RARE_MANDARIN = "新加坡政府"
SEARCHES = [
    RARE_ENGLISH,  # rare, long: the trigram index should find it
    RARE_MANDARIN,  # rare, Mandarin, five characters
    "the",  # three characters, in nearly every video
    "a",  # one character, in nearly every video
    "zq",  # two characters, in almost nothing: the bounded scan's worst case
    "政府",  # two Han characters
    "的",  # one Han character, in every Mandarin video
]


def main(database_url: str) -> None:
    settings = Settings(database_url=SecretStr(database_url))
    config = Config("alembic.ini")
    config.attributes["settings"] = settings
    command.upgrade(config, "head")
    started = time.monotonic()
    user_id = fill_library(database_url)
    print(f"Library built in {time.monotonic() - started:.0f} s")
    asyncio.run(explain_searches(settings, user_id))


def fill_library(database_url: str) -> uuid.UUID:
    """Write the library with COPY; returns the user whose searches are measured."""
    randomness = random.Random(2026)

    def new_id() -> uuid.UUID:
        return uuid.UUID(int=randomness.getrandbits(128), version=4)

    english_words = ENGLISH_FUNCTION_WORDS + [
        "".join(randomness.choices(SYLLABLES, k=randomness.randint(1, 4))) for _ in range(5000)
    ]
    english_weights = [1 / rank for rank in range(1, len(english_words) + 1)]
    han_weights = [1 / rank for rank in range(1, len(HAN) + 1)]

    def english(words: int) -> str:
        return " ".join(randomness.choices(english_words, english_weights, k=words)) + "."

    def mandarin(characters: int) -> str:
        return "".join(randomness.choices(HAN, han_weights, k=characters)) + "。"

    plain_url = make_url(database_url).set(drivername="postgresql").render_as_string(False)
    with psycopg.connect(plain_url) as connection:
        channel_ids = [new_id() for _ in range(CHANNELS)]
        copy_rows(
            connection,
            "channels (id, youtube_channel_id, name)",
            [(id_, f"UC{n:022d}", f"Channel {n}") for n, id_ in enumerate(channel_ids)],
        )
        user_ids = [new_id() for _ in range(USERS)]
        copy_rows(
            connection,
            "users (id, username, email, password_hash, role, status)",
            [
                (id_, f"user{n}", f"user{n}@example.org", "x", "user", "active")
                for n, id_ in enumerate(user_ids)
            ],
        )
        copy_rows(
            connection,
            "subscriptions (id, user_id, channel_id, enabled)",
            [
                (new_id(), user_id, channel_id, True)
                for user_id in user_ids
                for channel_id in randomness.sample(channel_ids, SUBSCRIPTIONS_PER_USER)
            ],
        )

        videos = [
            (new_id(), channel_id, number % 2 == 0)
            for number, channel_id in enumerate(
                channel_id for channel_id in channel_ids for _ in range(VIDEOS_PER_CHANNEL)
            )
        ]
        planted_english = set(randomness.sample([v for v in videos if v[2]], PLANTED_VIDEOS))
        planted_mandarin = set(randomness.sample([v for v in videos if not v[2]], PLANTED_VIDEOS))
        newest = datetime(2026, 12, 7, tzinfo=UTC)
        # In batches, so that the segments of only a few videos are held at once.
        for batch_start in range(0, len(videos), 200):
            video_rows: list[tuple[Any, ...]] = []
            segment_rows: list[tuple[Any, ...]] = []
            summary_rows: list[tuple[Any, ...]] = []
            for number in range(batch_start, min(batch_start + 200, len(videos))):
                video = videos[number]
                video_id, channel_id, is_english = video
                segments = [
                    english(randomness.randint(8, 16))
                    if is_english
                    else mandarin(randomness.randint(15, 30))
                    for _ in range(SEGMENTS_PER_VIDEO)
                ]
                if video in planted_english or video in planted_mandarin:
                    phrase = RARE_ENGLISH if is_english else RARE_MANDARIN
                    where = randomness.randrange(SEGMENTS_PER_VIDEO - 1)
                    if number % 3 == 0:  # across a boundary
                        middle = len(phrase) // 2
                        segments[where] += (" " if is_english else "") + phrase[:middle].strip()
                        segments[where + 1] = phrase[middle:].strip() + " " + segments[where + 1]
                    else:
                        segments[where] = phrase + " " + segments[where]
                published_at = newest - timedelta(minutes=randomness.randrange(365 * 24 * 60))
                youtube_video_id = f"v{number:010d}"
                video_rows.append(
                    (
                        video_id,
                        youtube_video_id,
                        channel_id,
                        english(7) if is_english else mandarin(12),
                        f"https://www.youtube.com/watch?v={youtube_video_id}",
                        published_at,
                        published_at.date(),
                        "exact",
                        "en" if is_english else "zh",
                        join_texts(segments),
                        "complete",
                        False,
                        "synthetic-asr",
                        "synthetic-aligner",
                    )
                )
                segment_rows.extend(
                    (video_id, index, index * 10_000, index * 10_000 + 9_000, segment, "[]")
                    for index, segment in enumerate(segments)
                )
                summary_rows.append(
                    (
                        new_id(),
                        video_id,
                        "en" if is_english else "zh",
                        "synthetic",
                        " ".join(english(15) for _ in range(6))
                        if is_english
                        else "".join(mandarin(40) for _ in range(6)),
                    )
                )
            copy_rows(
                connection,
                "videos (id, youtube_video_id, channel_id, title, youtube_url, published_at, "
                "publication_date, publication_precision, language, full_transcript, "
                "transcript_status, transcript_truncated, asr_model, aligner_model)",
                video_rows,
            )
            copy_rows(
                connection,
                "transcript_segments (video_id, segment_index, start_ms, end_ms, text, tokens)",
                segment_rows,
            )
            copy_rows(
                connection,
                "summaries (id, video_id, language, configuration_key, summary_text)",
                summary_rows,
            )
        connection.commit()
        connection.autocommit = True
        connection.execute("VACUUM ANALYZE")
        sizes = connection.execute(
            "SELECT (SELECT count(*) FROM videos), (SELECT count(*) FROM transcript_segments), "
            "pg_size_pretty(pg_database_size(current_database()))"
        ).fetchone()
        print(f"Videos, segments, database size: {sizes}")
    return user_ids[0]


async def explain_searches(settings: Settings, user_id: uuid.UUID) -> None:
    engine = create_database_engine(settings)
    statements: list[tuple[str, Any]] = []

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def remember(
        connection: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        # set_config sets the search's time limit; it is not a query worth a plan.
        if statement.lstrip().startswith("SELECT") and "set_config" not in statement:
            statements.append((statement, parameters))

    try:
        for typed in SEARCHES:
            statements.clear()
            async with AsyncSession(engine) as session:
                started = time.monotonic()
                results = await find_videos(
                    session,
                    user_id,
                    Search(search_text(typed)),
                    ZoneInfo("Asia/Singapore"),
                    21,
                    None,
                    60_000,
                )
                elapsed_ms = (time.monotonic() - started) * 1000
            print(f"\n=== {typed!r}: {len(results)} videos on the first page, {elapsed_ms:.0f} ms")
            for statement, parameters in list(statements):
                async with engine.connect() as connection:
                    plan = await connection.exec_driver_sql(
                        "EXPLAIN (ANALYZE, BUFFERS) " + statement, parameters
                    )
                    print("\n".join(row[0] for row in plan))
                    print("---")
    finally:
        await engine.dispose()


def copy_rows(connection: psycopg.Connection[Any], table: str, rows: list[tuple[Any, ...]]) -> None:
    with connection.cursor().copy(f"COPY {table} FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)


if __name__ == "__main__":
    main(sys.argv[1])
