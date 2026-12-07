"""WI-013: a video's transcript is stored whole or not at all, in order, and read back unchanged.

Written before the code they test (writing transcript timestamps is a risky
area). Each test runs against a migrated PostgreSQL database of its own. The
transcripts are synthetic.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime

import psycopg
import pytest
from sqlalchemy import create_engine, event, insert, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from n2watch.transcription.joining import is_cjk, join_texts
from n2watch.transcription.reconciliation import AlignmentError, TimedToken, is_spoken
from n2watch.transcription.segments import Segment, build_segments
from n2watch.videos.tables import TranscriptSegment, TranscriptStatus, Video
from n2watch.videos.transcripts import (
    StoredVideo,
    Transcript,
    VideoNotFound,
    read_full_transcript,
    read_transcript,
    read_video,
    store_first_transcript,
    store_transcript,
)

TOKEN_MS = 300  # length of each token in the test data
LOCK_WAIT_TIMEOUT_SECONDS = 10


# --- Test data -----------------------------------------------------------------


def aligner_tokens(recognised: str) -> list[TimedToken]:
    """Tokens as the aligner gives them: one per Han character, one per run of other letters and digits.

    Each lasts TOKEN_MS, back to back from 0 ms.
    """
    units: list[str] = []
    run = ""
    for char in recognised:
        if is_spoken(char) and not is_cjk(char):
            run += char
            continue
        if run:
            units.append(run)
            run = ""
        if is_spoken(char):
            units.append(char)
    if run:
        units.append(run)
    return [TimedToken(unit, i * TOKEN_MS, (i + 1) * TOKEN_MS) for i, unit in enumerate(units)]


def segment(text: str, start_ms: int, end_ms: int) -> Segment:
    """A segment timed by one token, as if the whole of it were one word."""
    return Segment(text, start_ms, end_ms, tokens=(TimedToken(text, start_ms, end_ms),))


def transcript(
    *segments: Segment,
    language: str | None = "en",
    truncated: bool = False,
    asr_model: str = "test-asr-model",
    aligner_model: str = "test-aligner-model",
) -> Transcript:
    return Transcript(
        language=language,
        segments=segments,
        truncated=truncated,
        asr_model=asr_model,
        aligner_model=aligner_model,
    )


OLD = transcript(
    segment("你好。", 0, 900),
    segment("今天很好。", 1_000, 2_500),
    segment("再见。", 3_000, 3_600),
    language="zh",
    truncated=True,
    asr_model="old-asr-model",
    aligner_model="old-aligner-model",
)
NEW = transcript(
    segment("Hello there.", 0, 1_200),
    segment("Goodbye.", 1_500, 2_000),
)


# --- Running against the database -----------------------------------------------


def run[T](database_url: str, scenario: Callable[[AsyncEngine], Awaitable[T]]) -> T:
    """Run an async scenario with an engine of its own."""

    async def main() -> T:
        engine = create_async_engine(database_url)
        try:
            return await scenario(engine)
        finally:
            await engine.dispose()

    return asyncio.run(main())


async def add_video(engine: AsyncEngine) -> uuid.UUID:
    """A discovered video with no transcript yet (discovery builds these in M2 slice 3)."""
    async with AsyncSession(engine) as session, session.begin():
        inserted = await session.execute(
            insert(Video).values(youtube_video_id="AAAAAAAAAAA").returning(Video.id)
        )
        return inserted.scalar_one()


async def store(engine: AsyncEngine, video_id: uuid.UUID, stored: Transcript) -> None:
    async with AsyncSession(engine) as session, session.begin():
        await store_transcript(session, video_id, stored)


async def read(engine: AsyncEngine, video_id: uuid.UUID) -> Transcript | None:
    async with AsyncSession(engine) as session:
        return await read_transcript(session, video_id)


async def full_text(engine: AsyncEngine, video_id: uuid.UUID) -> str | None:
    async with AsyncSession(engine) as session:
        return await read_full_transcript(session, video_id)


async def segment_rows(engine: AsyncEngine, video_id: uuid.UUID) -> list[tuple[int, int]]:
    """The video's segment rows as (row ID, segment index), in index order."""
    async with AsyncSession(engine) as session:
        rows = await session.execute(
            select(TranscriptSegment.id, TranscriptSegment.segment_index)
            .where(TranscriptSegment.video_id == video_id)
            .order_by(TranscriptSegment.segment_index)
        )
        return [(row_id, index) for row_id, index in rows]


async def video_state(engine: AsyncEngine, video_id: uuid.UUID) -> tuple[str, datetime]:
    """The video's transcript status and when its row last changed."""
    async with AsyncSession(engine) as session:
        row = (
            await session.execute(
                select(Video.transcript_status, Video.updated_at).where(Video.id == video_id)
            )
        ).one()
        return row.transcript_status, row.updated_at


# --- AC-11: one canonical transcript, two representations ---------------------------


@pytest.mark.parametrize(
    ("recognised", "expected_full_text"),
    [
        pytest.param(
            "Singapore has invested heavily in AI. Many Singaporean companies are adopting AI.",
            "Singapore has invested heavily in AI. Many Singaporean companies are adopting AI.",
            id="english",
        ),
        pytest.param(
            "新加坡政府投资了人工智能。很多公司正在采用！对吗？",
            "新加坡政府投资了人工智能。很多公司正在采用！对吗？",
            id="mandarin",
        ),
        pytest.param(
            "我用iPhone 拍的。It costs 3.5 dollars at 35℃. COVID-19 is over!",
            "我用iPhone 拍的。 It costs 3.5 dollars at 35℃. COVID-19 is over!",
            id="mixed-with-symbols",
        ),
    ],
)
def test_ac11_the_readable_transcript_is_the_segments_text_joined_with_no_word_changed(
    migrated_database_url: str, recognised: str, expected_full_text: str
) -> None:
    """AC-11: the full text comes from the stored segments alone; store_transcript has no recogniser.

    A boundary between Mandarin and English gets a space (WI-007); no character
    of the recognised text is added, lost or changed.
    """
    segments = build_segments(recognised, aligner_tokens(recognised))
    assert len(segments) > 1

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        await store(engine, video_id, transcript(*segments))

        stored = await read(engine, video_id)
        readable = await full_text(engine, video_id)
        assert stored is not None
        assert readable == expected_full_text
        assert readable == join_texts(stored_segment.text for stored_segment in stored.segments)
        assert "".join(readable.split()) == "".join(recognised.split())

    run(migrated_database_url, scenario)


# --- C1: replaced wholly or not at all ------------------------------------------------


def test_c1_a_replacement_leaves_nothing_of_the_old_transcript(migrated_database_url: str) -> None:
    """C1: three old segments become two new ones; language, flag, model names and full text go with them."""

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        await store(engine, video_id, OLD)
        await store(engine, video_id, NEW)

        assert await read(engine, video_id) == NEW
        assert await full_text(engine, video_id) == "Hello there. Goodbye."
        assert [index for _, index in await segment_rows(engine, video_id)] == [0, 1]

    run(migrated_database_url, scenario)


@pytest.mark.parametrize("has_old_transcript", [True, False], ids=["replacement", "first"])
def test_c1_a_failure_inside_the_store_leaves_the_old_transcript_whole(
    migrated_database_url: str, has_old_transcript: bool
) -> None:
    """C1: the last new row is refused (PostgreSQL text cannot hold a NUL byte) after the old rows were deleted.

    With no old transcript the video stays pending: a partial transcript is never complete (FR-08).
    """
    refused = transcript(segment("Hello there.", 0, 1_200), segment("Good\x00bye.", 1_500, 2_000))

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        if has_old_transcript:
            await store(engine, video_id, OLD)
        rows_before = await segment_rows(engine, video_id)

        with pytest.raises(DBAPIError):
            await store(engine, video_id, refused)

        assert await segment_rows(engine, video_id) == rows_before
        if has_old_transcript:
            assert await read(engine, video_id) == OLD
            assert await full_text(engine, video_id) == "你好。今天很好。再见。"
        else:
            assert await read(engine, video_id) is None
            assert await full_text(engine, video_id) is None
            assert (await video_state(engine, video_id))[0] == TranscriptStatus.PENDING

    run(migrated_database_url, scenario)


class LeaseLost(Exception):
    """Stands in for the worker finding, after the store, that its job is no longer its own."""


def test_c1_a_failure_later_in_the_callers_transaction_leaves_the_old_transcript_whole(
    migrated_database_url: str,
) -> None:
    """C1: store_transcript commits nothing itself, so the caller's failure undoes the whole replacement."""

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        await store(engine, video_id, OLD)

        with pytest.raises(LeaseLost):
            async with AsyncSession(engine) as session, session.begin():
                await store_transcript(session, video_id, NEW)
                raise LeaseLost

        assert await read(engine, video_id) == OLD
        assert await full_text(engine, video_id) == "你好。今天很好。再见。"

    run(migrated_database_url, scenario)


def test_c1_another_transaction_sees_the_old_transcript_until_the_replacement_commits(
    migrated_database_url: str,
) -> None:
    """C1: no reader ever sees a half-written transcript."""

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        await store(engine, video_id, OLD)

        async with AsyncSession(engine) as writer, writer.begin():
            await store_transcript(writer, video_id, NEW)
            assert await read(engine, video_id) == OLD
            assert await full_text(engine, video_id) == "你好。今天很好。再见。"

        assert await read(engine, video_id) == NEW
        assert await full_text(engine, video_id) == "Hello there. Goodbye."

    run(migrated_database_url, scenario)


def test_c1_a_change_committed_while_a_transcript_is_read_does_not_mix_into_it(
    migrated_database_url: str,
) -> None:
    """C1: another writer commits right after the reader's first statement; the reader still gets one transcript.

    Had the video's row and its segments been read in two statements, the
    reader would get the old language with no segments.
    """
    other_writer = create_engine(migrated_database_url)

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        await store(engine, video_id, OLD)
        statements_read = 0

        def commit_a_change_after_the_first_statement(*_: object) -> None:
            nonlocal statements_read
            statements_read += 1
            if statements_read != 1:
                return
            with other_writer.begin() as connection:
                connection.execute(
                    text("DELETE FROM transcript_segments WHERE video_id = :video_id"),
                    {"video_id": video_id},
                )

        event.listen(
            engine.sync_engine, "after_cursor_execute", commit_a_change_after_the_first_statement
        )
        assert await read(engine, video_id) == OLD
        event.remove(
            engine.sync_engine, "after_cursor_execute", commit_a_change_after_the_first_statement
        )

        assert await read(engine, video_id) == transcript(
            language="zh",
            truncated=True,
            asr_model="old-asr-model",
            aligner_model="old-aligner-model",
        )

    try:
        run(migrated_database_url, scenario)
    finally:
        other_writer.dispose()


# --- C2: impossible times are refused ---------------------------------------------------


@pytest.mark.parametrize(
    "segments",
    [
        pytest.param((segment("Hello.", -1, 500),), id="negative-start"),
        pytest.param((segment("Hello.", 500, 499),), id="end-before-start"),
        pytest.param(
            (segment("Hello.", 1_000, 1_500), segment("Again.", 999, 2_000)),
            id="start-before-the-previous-start",
        ),
    ],
)
def test_c2_impossible_times_are_refused_before_anything_is_written(
    migrated_database_url: str, segments: tuple[Segment, ...]
) -> None:
    """C2: the pipeline's order check runs again before the old transcript is touched (§19.6, FR-09)."""

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        await store(engine, video_id, OLD)
        rows_before = await segment_rows(engine, video_id)

        with pytest.raises(AlignmentError):
            await store(engine, video_id, transcript(*segments))

        assert await segment_rows(engine, video_id) == rows_before
        assert await read(engine, video_id) == OLD

    run(migrated_database_url, scenario)


INSERT_SEGMENT = (
    "INSERT INTO transcript_segments (video_id, segment_index, start_ms, end_ms, text, tokens) "
    "VALUES (:video_id, {index}, {start_ms}, {end_ms}, 'Hello.', '{tokens}')"
)


@pytest.mark.parametrize(
    ("statement", "constraint"),
    [
        pytest.param(
            INSERT_SEGMENT.format(index=2, start_ms=-1, end_ms=500, tokens="[]"),
            "ck_transcript_segments_start_not_negative",
            id="negative-start",
        ),
        pytest.param(
            INSERT_SEGMENT.format(index=2, start_ms=500, end_ms=499, tokens="[]"),
            "ck_transcript_segments_end_not_before_start",
            id="end-before-start",
        ),
        pytest.param(
            INSERT_SEGMENT.format(index=-1, start_ms=0, end_ms=500, tokens="[]"),
            "ck_transcript_segments_index_not_negative",
            id="negative-index",
        ),
        pytest.param(
            INSERT_SEGMENT.format(index=1, start_ms=0, end_ms=500, tokens="[]"),
            "uq_transcript_segments_video_id",
            id="repeated-index",
        ),
        pytest.param(
            INSERT_SEGMENT.format(index=2, start_ms=0, end_ms=500, tokens="{}"),
            "ck_transcript_segments_tokens_a_list",
            id="tokens-not-a-list",
        ),
        pytest.param(
            "UPDATE videos SET transcript_status = 'finished' WHERE id = :video_id",
            "ck_videos_transcript_status",
            id="unknown-status",
        ),
        pytest.param(
            "UPDATE videos SET asr_model = NULL WHERE id = :video_id",
            "ck_videos_complete_transcript_recorded",
            id="complete-without-its-model",
        ),
    ],
)
def test_c2_the_database_refuses_rows_with_impossible_times_or_positions(
    migrated_database_url: str, statement: str, constraint: str
) -> None:
    """C2: the per-row rules are constraints, so code that bypasses store_transcript is refused too.

    The video already has segments 0 and 1; each statement breaks exactly one constraint.
    """

    async def stored_video(engine: AsyncEngine) -> uuid.UUID:
        video_id = await add_video(engine)
        await store(
            engine, video_id, transcript(segment("One.", 0, 400), segment("Two.", 400, 800))
        )
        return video_id

    video_id = run(migrated_database_url, stored_video)

    engine = create_engine(migrated_database_url)
    try:
        with pytest.raises(IntegrityError) as refusal, engine.begin() as connection:
            connection.execute(text(statement), {"video_id": video_id})
    finally:
        engine.dispose()

    assert isinstance(refusal.value.orig, psycopg.errors.IntegrityError)
    assert refusal.value.orig.diag.constraint_name == constraint


def test_c2_a_segment_starting_inside_the_previous_one_is_kept(migrated_database_url: str) -> None:
    """C2: an overlap in time with starts still in order is not refused (see the work item's Approach)."""
    overlapping = transcript(segment("One.", 0, 1_000), segment("Two.", 800, 1_500))

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        await store(engine, video_id, overlapping)

        assert await read(engine, video_id) == overlapping

    run(migrated_database_url, scenario)


# --- C3: idempotent, and read back unchanged -------------------------------------------


def test_c3_storing_the_same_transcript_again_changes_nothing(migrated_database_url: str) -> None:
    """C3: the same segment rows, and the video row untouched."""

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        await store(engine, video_id, OLD)
        rows_before = await segment_rows(engine, video_id)
        state_before = await video_state(engine, video_id)

        await store(engine, video_id, OLD)

        assert await segment_rows(engine, video_id) == rows_before
        assert await video_state(engine, video_id) == state_before
        assert await read(engine, video_id) == OLD

    run(migrated_database_url, scenario)


def test_c3_what_is_read_back_is_what_was_stored(migrated_database_url: str) -> None:
    """C3: segments in order, text exactly as recognised (AC-25), every token, and what made them."""
    recognised = "我用iPhone 拍的，1+1=2。 COVID-19 cost $3.5 at 35℃? Yes!"
    stored = transcript(
        *build_segments(recognised, aligner_tokens(recognised)),
        language=None,
        truncated=True,
        asr_model="asr-model@revision-a",
        aligner_model="aligner-model@revision-b",
    )

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        await store(engine, video_id, stored)

        assert await read(engine, video_id) == stored

    run(migrated_database_url, scenario)


def test_c3_a_transcript_with_no_speech_is_complete_and_empty(migrated_database_url: str) -> None:
    """C3: a silent video has a transcript with no segments, not a missing one."""
    silent = transcript(language=None)

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        await store(engine, video_id, silent)

        assert await read(engine, video_id) == silent
        assert await full_text(engine, video_id) == ""

    run(migrated_database_url, scenario)


# --- C4: two writers at once ---------------------------------------------------------------


async def wait_until_a_query_waits_for_a_lock(engine: AsyncEngine) -> None:
    async with asyncio.timeout(LOCK_WAIT_TIMEOUT_SECONDS):
        while True:
            async with engine.connect() as connection:
                waiting = await connection.scalar(
                    text(
                        "SELECT count(*) FROM pg_stat_activity "
                        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
                    )
                )
            if waiting:
                return
            await asyncio.sleep(0.01)


def test_c4_two_replacements_at_once_take_turns(migrated_database_url: str) -> None:
    """C4: the second writer waits for the first to commit, then replaces its transcript wholly."""
    first = transcript(segment("First.", 0, 500), segment("Still first.", 600, 900))
    second = transcript(segment("Second.", 0, 700))

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        await store(engine, video_id, OLD)

        async with AsyncSession(engine) as session, session.begin():
            await store_transcript(session, video_id, first)
            second_writer = asyncio.create_task(store(engine, video_id, second))
            await wait_until_a_query_waits_for_a_lock(engine)
        await second_writer

        assert await read(engine, video_id) == second
        assert [index for _, index in await segment_rows(engine, video_id)] == [0]

    run(migrated_database_url, scenario)


def test_c4_two_writers_of_the_same_transcript_at_once_store_it_once(
    migrated_database_url: str,
) -> None:
    """C4, C3: the second writer waits, then finds the same transcript and writes nothing."""

    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)

        async with AsyncSession(engine) as session, session.begin():
            await store_transcript(session, video_id, NEW)
            rows = await session.execute(
                select(TranscriptSegment.id, TranscriptSegment.segment_index).order_by(
                    TranscriptSegment.segment_index
                )
            )
            rows_of_the_first = [(row_id, index) for row_id, index in rows]
            second_writer = asyncio.create_task(store(engine, video_id, NEW))
            await wait_until_a_query_waits_for_a_lock(engine)
        await second_writer

        assert await segment_rows(engine, video_id) == rows_of_the_first
        assert await read(engine, video_id) == NEW

    run(migrated_database_url, scenario)


# --- C5: the video must exist --------------------------------------------------------------


def test_c5_a_transcript_for_a_missing_video_is_refused(migrated_database_url: str) -> None:
    async def scenario(engine: AsyncEngine) -> None:
        missing = uuid.uuid4()

        with pytest.raises(VideoNotFound):
            await store(engine, missing, NEW)

        async with AsyncSession(engine) as session:
            stored_rows = await session.scalar(select(TranscriptSegment.id).limit(1))
        assert stored_rows is None

    run(migrated_database_url, scenario)


# --- WI-017: the pipeline's normal path stores a transcript once ---------------------------


def test_wi017_c1_a_first_transcript_is_stored_and_a_complete_one_is_kept(
    migrated_database_url: str,
) -> None:
    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        async with AsyncSession(engine) as session, session.begin():
            assert await store_first_transcript(session, video_id, OLD) is True
        async with AsyncSession(engine) as session, session.begin():
            assert await store_first_transcript(session, video_id, NEW) is False

        assert await read(engine, video_id) == OLD

        with pytest.raises(VideoNotFound):
            async with AsyncSession(engine) as session, session.begin():
                await store_first_transcript(session, uuid.uuid4(), NEW)

    run(migrated_database_url, scenario)


def test_wi017_a_videos_state_is_read_for_the_pipeline(migrated_database_url: str) -> None:
    async def scenario(engine: AsyncEngine) -> None:
        video_id = await add_video(engine)
        async with AsyncSession(engine) as session:
            before = await read_video(session, video_id)
        await store(engine, video_id, OLD)
        async with AsyncSession(engine) as session:
            after = await read_video(session, video_id)
            missing = await read_video(session, uuid.uuid4())

        assert before == StoredVideo("AAAAAAAAAAA", title=None, transcript_complete=False)
        assert after == StoredVideo("AAAAAAAAAAA", title=None, transcript_complete=True)
        assert missing is None

    run(migrated_database_url, scenario)
