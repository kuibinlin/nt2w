"""The synthetic library the load test runs on (WI-030): 100 accounts and 5,000 subscriptions.

Written straight into an empty, migrated database with COPY. Nothing in it is
real and nothing here contacts YouTube. The sizes and proportions follow the
specification's capacity model (§17.9) and are explained in the work item:

- 1,500 channels. Each of the 100 users follows 15 channels that together give
  every channel a follower, and 35 more drawn with weights that fall with a
  channel's popularity, so that popular channels are shared by many users.
  About 5% of the 5,000 subscriptions are paused.
- 20 videos per channel over the last 40 days (0.5 uploads a day). 90% have a
  transcript and a summary, 5% a transcript only, 5% wait for their job.
  Half are English and half Mandarin, 150 segments each, from the vocabulary
  of WI-020's plan measurement, so that the two corpora are alike.
- The job history 40 days of the queue leave behind: a `process_video` and a
  `summarise_video` job per video, three discovery checks a day per channel,
  a delivery per follower of each summarised video, each with its outbox event.

Every title holds its channel's marker word (`chan0042`), which the isolation
probes search for. Random choices are seeded: two runs build the same library.
"""

import itertools
import random
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import psycopg

from nt2w.transcription.joining import join_texts
from tests.performance.search_query_plans import (
    ENGLISH_FUNCTION_WORDS,
    HAN,
    RARE_ENGLISH,
    RARE_MANDARIN,
    SYLLABLES,
)

USERS = 100
CHANNELS = 1_500
SUBSCRIPTIONS_PER_USER = 50
PAUSED_SHARE = 0.05
VIDEOS_PER_CHANNEL = 20
LIBRARY_DAYS = 40
SEGMENTS_PER_VIDEO = 150
TRANSCRIPT_ONLY_SHARE = 0.05
WAITING_SHARE = 0.05
DISCOVERY_CHECKS_PER_DAY = 3
PLANTED_VIDEOS = 30
"""Videos that hold each planted phrase, a third of them across a segment boundary."""
LONG_PHRASE = "the harbour opens at dawn and the ships wait for the tide"
"""Planted in English videos: the long query, 57 characters."""

PASSWORD = "load-test-password"
"""Every account's; made up, and the accounts live only in the throwaway stack."""


@dataclass
class Library:
    """What the load test needs to know of the library it seeded: accounts and who may see what."""

    usernames: list[str]
    visible_channels: dict[str, set[str]]
    """Per username: the YouTube IDs of the channels followed with an enabled subscription."""
    paused_channels: dict[str, set[str]]
    """Per username: the channels the user follows but has paused."""
    all_channels: list[str]
    marker_of: dict[str, str]
    """Per channel: the word every one of its titles holds."""
    a_video_of: dict[str, str] = field(default_factory=dict)
    """Per channel: one of its videos' YouTube IDs."""


def marker(channel_number: int) -> str:
    return f"chan{channel_number:04d}"


def seed_library(connection: psycopg.Connection[Any], password_hash: str, now: datetime) -> Library:
    """Write the synthetic library through `connection` and commit it."""
    randomness = random.Random(2030)

    def new_id() -> uuid.UUID:
        return uuid.UUID(int=randomness.getrandbits(128), version=4)

    text = _TextMaker(randomness)
    long_ago = now - timedelta(days=LIBRARY_DAYS + 1)
    # Everything in the history happened before `now`, so that the load test
    # can tell a job a worker claimed during the run from one seeded as done.
    history_end = now - timedelta(hours=1)

    channel_ids = [new_id() for _ in range(CHANNELS)]
    youtube_channel_ids = [f"UCload{n:018d}" for n in range(CHANNELS)]
    _copy(
        connection,
        "channels (id, youtube_channel_id, name, created_at)",
        (
            (channel_ids[n], youtube_channel_ids[n], f"Load channel {n}", long_ago)
            for n in range(CHANNELS)
        ),
    )

    usernames = [f"load{n:03d}" for n in range(USERS)]
    user_ids = [new_id() for _ in range(USERS)]
    _copy(
        connection,
        "users (id, username, email, password_hash, role, status, created_at)",
        (
            (
                user_ids[n],
                usernames[n],
                f"{usernames[n]}@example.org",
                password_hash,
                "user",
                "active",
                long_ago,
            )
            for n in range(USERS)
        ),
    )

    library = Library(
        usernames=usernames,
        visible_channels={name: set() for name in usernames},
        paused_channels={name: set() for name in usernames},
        all_channels=youtube_channel_ids,
        marker_of={youtube_channel_ids[n]: marker(n) for n in range(CHANNELS)},
    )
    followers: dict[int, list[uuid.UUID]] = {n: [] for n in range(CHANNELS)}
    subscription_rows = []
    covering = CHANNELS // USERS
    popularity = list(itertools.accumulate(1 / (rank + 1) ** 0.8 for rank in range(CHANNELS)))
    for user_number, user_id in enumerate(user_ids):
        followed = set(range(user_number * covering, (user_number + 1) * covering))
        while len(followed) < SUBSCRIPTIONS_PER_USER:
            followed.add(randomness.choices(range(CHANNELS), cum_weights=popularity)[0])
        username = usernames[user_number]
        for channel_number in sorted(followed):
            enabled = randomness.random() >= PAUSED_SHARE
            youtube_channel_id = youtube_channel_ids[channel_number]
            if enabled:
                library.visible_channels[username].add(youtube_channel_id)
                followers[channel_number].append(user_id)
            else:
                library.paused_channels[username].add(youtube_channel_id)
            subscription_rows.append(
                (new_id(), user_id, channel_ids[channel_number], enabled, long_ago, long_ago, now)
            )
    _copy(
        connection,
        "subscriptions (id, user_id, channel_id, enabled, created_at, "
        "initial_sync_completed_at, last_successful_discovery_at)",
        subscription_rows,
    )

    jobs = _JobHistory(new_id)
    for day in range(LIBRARY_DAYS):
        for check in range(DISCOVERY_CHECKS_PER_DAY):
            checked_at = history_end - timedelta(days=day, hours=8 * check)
            for channel_id in channel_ids:
                jobs.add("discovery", f"discovery:load:{channel_id}:{day}:{check}", checked_at)

    video_count = CHANNELS * VIDEOS_PER_CHANNEL
    english_videos = range(0, video_count, 2)  # even numbers; odd ones are Mandarin
    mandarin_videos = range(1, video_count, 2)
    planted_phrase = dict.fromkeys(randomness.sample(english_videos, PLANTED_VIDEOS), RARE_ENGLISH)
    planted_phrase |= dict.fromkeys(
        randomness.sample(mandarin_videos, PLANTED_VIDEOS), RARE_MANDARIN
    )
    long_candidates = [number for number in english_videos if number not in planted_phrase]
    planted_phrase |= dict.fromkeys(randomness.sample(long_candidates, PLANTED_VIDEOS), LONG_PHRASE)
    # In batches, so that the segments of only a few videos are held at once.
    for batch_start in range(0, video_count, 500):
        video_rows: list[tuple[Any, ...]] = []
        segment_rows: list[tuple[Any, ...]] = []
        summary_rows: list[tuple[Any, ...]] = []
        for number in range(batch_start, min(batch_start + 500, video_count)):
            channel_number = number // VIDEOS_PER_CHANNEL
            video_id = new_id()
            youtube_video_id = f"L{number:010d}"
            youtube_channel_id = youtube_channel_ids[channel_number]
            library.a_video_of.setdefault(youtube_channel_id, youtube_video_id)
            is_english = number % 2 == 0
            language = "en" if is_english else "zh"
            published_at = history_end - timedelta(
                minutes=randomness.randrange(LIBRARY_DAYS * 24 * 60)
            )
            share = randomness.random()
            is_waiting = share < WAITING_SHARE
            is_summarised = share >= WAITING_SHARE + TRANSCRIPT_ONLY_SHARE

            title = (
                (text.english(6) if is_english else text.mandarin(12))
                + " "
                + marker(channel_number)
            )
            full_transcript = None
            if not is_waiting:
                segments = [
                    text.english(randomness.randint(8, 16))
                    if is_english
                    else text.mandarin(randomness.randint(15, 30))
                    for _ in range(SEGMENTS_PER_VIDEO)
                ]
                if number in planted_phrase:
                    _plant(planted_phrase[number], segments, randomness, number % 3 == 0)
                full_transcript = join_texts(segments)
                segment_rows.extend(
                    (video_id, index, index * 8_000, index * 8_000 + 7_000, segment, "[]")
                    for index, segment in enumerate(segments)
                )
            video_rows.append(
                (
                    video_id,
                    youtube_video_id,
                    channel_ids[channel_number],
                    title,
                    f"https://www.youtube.com/watch?v={youtube_video_id}",
                    published_at,
                    published_at.date(),
                    "exact",
                    1_200,
                    None if is_waiting else language,
                    full_transcript,
                    "pending" if is_waiting else "complete",
                    False,
                    None if is_waiting else "load-asr",
                    None if is_waiting else "load-aligner",
                    published_at,
                )
            )

            processed_at = published_at + timedelta(minutes=30)
            if is_waiting:
                jobs.add("process_video", f"process_video:{video_id}", now, video_id, waiting=True)
                continue
            jobs.add("process_video", f"process_video:{video_id}", processed_at, video_id)
            if not is_summarised:
                jobs.add(
                    "summarise_video", f"summarise_video:{video_id}", now, video_id, waiting=True
                )
                continue
            jobs.add("summarise_video", f"summarise_video:{video_id}", processed_at, video_id)
            summary_rows.append(
                (new_id(), video_id, language, "load")
                + (
                    " ".join(text.english(15) for _ in range(6))
                    if is_english
                    else "".join(text.mandarin(40) for _ in range(6)),
                )
            )
            for _follower in followers[channel_number]:
                jobs.add("delivery", f"delivery:{new_id()}", processed_at, video_id)

        _copy(
            connection,
            "videos (id, youtube_video_id, channel_id, title, youtube_url, published_at, "
            "publication_date, publication_precision, duration_seconds, language, "
            "full_transcript, transcript_status, transcript_truncated, asr_model, "
            "aligner_model, created_at)",
            video_rows,
        )
        _copy(
            connection,
            "transcript_segments (video_id, segment_index, start_ms, end_ms, text, tokens)",
            segment_rows,
        )
        _copy(
            connection,
            "summaries (id, video_id, language, configuration_key, summary_text)",
            summary_rows,
        )

    _copy(
        connection,
        "processing_jobs (id, job_key, stage, video_id, status, attempts, fencing_token, "
        "available_at, claimed_at, heartbeat_at, finished_at, created_at)",
        jobs.rows,
    )
    _copy(connection, "outbox_events (job_id, available_at, published_at)", jobs.events)
    connection.commit()
    return library


class _TextMaker:
    """English and Mandarin text with word frequencies roughly following Zipf's law."""

    def __init__(self, randomness: random.Random) -> None:
        self._randomness = randomness
        self._english_words = ENGLISH_FUNCTION_WORDS + [
            "".join(randomness.choices(SYLLABLES, k=randomness.randint(1, 4))) for _ in range(5000)
        ]
        self._english_weights = list(
            itertools.accumulate(1 / rank for rank in range(1, len(self._english_words) + 1))
        )
        self._han_weights = list(itertools.accumulate(1 / rank for rank in range(1, len(HAN) + 1)))

    def english(self, words: int) -> str:
        chosen = self._randomness.choices(
            self._english_words, cum_weights=self._english_weights, k=words
        )
        return " ".join(chosen) + "."

    def mandarin(self, characters: int) -> str:
        chosen = self._randomness.choices(HAN, cum_weights=self._han_weights, k=characters)
        return "".join(chosen) + "。"


class _JobHistory:
    """The job rows and outbox events of the history, for one COPY each at the end."""

    def __init__(self, new_id: Callable[[], uuid.UUID]) -> None:
        self._new_id = new_id
        self.rows: list[tuple[Any, ...]] = []
        self.events: list[tuple[Any, ...]] = []

    def add(
        self,
        stage: str,
        job_key: str,
        created_at: datetime,
        video_id: uuid.UUID | None = None,
        *,
        waiting: bool = False,
    ) -> None:
        """A job that succeeded a few seconds after `created_at`, or one still waiting.

        No worker of the load-test stack runs a waiting job (it has no
        transcription worker and no summary model). Its event is not published
        yet: the dispatcher publishes it once the seed is committed, and the
        load test waits for that before it measures.
        """
        job_id = self._new_id()
        if waiting:
            self.rows.append(
                (
                    job_id,
                    job_key,
                    stage,
                    video_id,
                    "queued",
                    0,
                    0,
                    created_at,
                    None,
                    None,
                    None,
                    created_at,
                )
            )
            self.events.append((job_id, created_at, None))
            return
        finished_at = created_at + timedelta(seconds=5)
        self.rows.append(
            (
                job_id,
                job_key,
                stage,
                video_id,
                "succeeded",
                1,
                1,
                created_at,
                created_at,
                finished_at,
                finished_at,
                created_at,
            )
        )
        self.events.append((job_id, created_at, created_at))


def _plant(phrase: str, segments: list[str], randomness: random.Random, across: bool) -> None:
    where = randomness.randrange(len(segments) - 1)
    if not across:
        segments[where] = phrase + " " + segments[where]
        return
    middle = len(phrase) // 2
    separator = " " if phrase.isascii() else ""  # Han characters are joined without a space
    segments[where] += separator + phrase[:middle].strip()
    segments[where + 1] = phrase[middle:].strip() + " " + segments[where + 1]


def _copy(connection: psycopg.Connection[Any], table: str, rows: Iterable[Sequence[Any]]) -> None:
    with connection.cursor().copy(f"COPY {table} FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)
