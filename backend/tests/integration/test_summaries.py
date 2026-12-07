"""WI-012: a video is summarised once per language and configuration, against a real PostgreSQL.

The chat model is a fake at its seam; the table, its constraint and the
transactions are real. `summarise` runs the three steps as the summary job will
(find, write outside any transaction, store); the job's own lease and outbox
come in M3 slice 7.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from n2watch.core.database import create_database_engine
from n2watch.core.settings import Settings
from n2watch.summaries.chat_model import ChatMessage, ChatModelUnavailable
from n2watch.summaries.service import (
    CompletedTranscript,
    StoredSummary,
    find_summary,
    store_summary,
    write_summary,
)
from n2watch.summaries.summarising import SummaryImpossible, configuration_key
from n2watch.summaries.tables import Summary
from n2watch.videos.tables import Video

# Two videos every test database holds (see with_database).
VIDEO_ID = uuid.uuid4()
OTHER_VIDEO_ID = uuid.uuid4()

TRANSCRIPT = CompletedTranscript(
    video_id=VIDEO_ID,
    title="Rain in Singapore",
    language="en",
    segment_texts=["It rained all week.", "The reservoirs are full."],
)


@dataclass
class FakeChatModel:
    name: str = "fake-model:1b"
    context_tokens: int = 8192
    reply: str = "A summary of the rain."
    calls: int = 0
    fail_first_calls: int = 0
    while_running: Callable[[], Awaitable[None]] | None = None
    seen: list[Sequence[ChatMessage]] = field(default_factory=list)

    async def complete(self, messages: Sequence[ChatMessage], *, max_output_tokens: int) -> str:
        self.calls += 1
        self.seen.append(messages)
        if self.calls <= self.fail_first_calls:
            raise ChatModelUnavailable("the model server did not answer")
        if self.while_running is not None:
            await self.while_running()
        return self.reply


def with_database(database_url: str, work: Callable[[AsyncEngine], Awaitable[Any]]) -> Any:
    async def run() -> Any:
        engine = create_database_engine(Settings(database_url=SecretStr(database_url)))
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    insert(Video),
                    [
                        {"id": VIDEO_ID, "youtube_video_id": "AAAAAAAAAAA"},
                        {"id": OTHER_VIDEO_ID, "youtube_video_id": "BBBBBBBBBBB"},
                    ],
                )
            return await work(engine)
        finally:
            await engine.dispose()

    return asyncio.run(run())


async def summarise(
    engine: AsyncEngine, model: FakeChatModel, transcript: CompletedTranscript = TRANSCRIPT
) -> StoredSummary:
    async with AsyncSession(engine) as session:
        async with session.begin():
            existing = await find_summary(session, model, transcript)
        if existing is not None:
            return existing
        summary_text = await write_summary(model, transcript)
        async with session.begin():
            return await store_summary(session, model, transcript, summary_text)


async def stored_summaries(engine: AsyncEngine) -> list[tuple[uuid.UUID, str, str, str]]:
    async with AsyncSession(engine) as session:
        rows = await session.execute(
            select(
                Summary.video_id, Summary.language, Summary.configuration_key, Summary.summary_text
            ).order_by(Summary.created_at)
        )
        return [(row[0], row[1], row[2], row[3]) for row in rows]


def test_c1_a_summary_is_stored_under_its_video_language_and_configuration(
    migrated_database_url: str,
) -> None:
    model = FakeChatModel()

    async def work(engine: AsyncEngine) -> None:
        summary = await summarise(engine, model)

        assert summary.summary_text == "A summary of the rain."
        assert await stored_summaries(engine) == [
            (
                TRANSCRIPT.video_id,
                "en",
                configuration_key(model, TRANSCRIPT.segment_texts),
                "A summary of the rain.",
            )
        ]

    with_database(migrated_database_url, work)


def test_ac07_a_summarised_video_is_not_summarised_again(migrated_database_url: str) -> None:
    """AC-07, the summary stage's part: no identical summary inference on a repeat."""
    model = FakeChatModel()

    async def work(engine: AsyncEngine) -> None:
        first = await summarise(engine, model)
        again = await summarise(engine, model)

        assert again.id == first.id
        assert model.calls == 1
        assert len(await stored_summaries(engine)) == 1

    with_database(migrated_database_url, work)


def test_ac08_a_failed_summary_stores_nothing_and_a_retry_writes_it(
    migrated_database_url: str,
) -> None:
    """AC-08, the summary stage's part: the stage takes the transcript as input and only
    writes the summaries table, so a failure leaves nothing behind and a retry needs no ASR."""
    model = FakeChatModel(fail_first_calls=1)

    async def work(engine: AsyncEngine) -> None:
        with pytest.raises(ChatModelUnavailable):
            await summarise(engine, model)
        assert await stored_summaries(engine) == []

        summary = await summarise(engine, model)

        assert summary.summary_text == "A summary of the rain."
        assert model.calls == 2
        assert len(await stored_summaries(engine)) == 1

    with_database(migrated_database_url, work)


def test_c3_a_transcript_that_cannot_be_summarised_stores_nothing(
    migrated_database_url: str,
) -> None:
    model = FakeChatModel()
    silent = CompletedTranscript(
        video_id=OTHER_VIDEO_ID, title="Silence", language="en", segment_texts=[]
    )

    async def work(engine: AsyncEngine) -> None:
        with pytest.raises(SummaryImpossible):
            await summarise(engine, model, silent)
        assert await stored_summaries(engine) == []

    with_database(migrated_database_url, work)


def test_c1_a_summary_stored_by_another_worker_meanwhile_wins_without_an_error(
    migrated_database_url: str,
) -> None:
    """Two writers race: the constraint keeps one row and both callers get the same one."""

    async def work(engine: AsyncEngine) -> None:
        competitor = FakeChatModel(reply="The other worker's summary.")

        async def another_worker_finishes_first() -> None:
            await summarise(engine, competitor)

        model = FakeChatModel(while_running=another_worker_finishes_first)

        summary = await summarise(engine, model)

        assert summary.summary_text == "The other worker's summary."
        assert [row[3] for row in await stored_summaries(engine)] == ["The other worker's summary."]

    with_database(migrated_database_url, work)


def test_c1_the_database_refuses_a_second_summary_for_the_same_variant(
    migrated_database_url: str,
) -> None:
    row = {
        "video_id": OTHER_VIDEO_ID,
        "language": "en",
        "configuration_key": "model=x;prompt=1;context=8192",
        "summary_text": "Text.",
    }

    async def work(engine: AsyncEngine) -> None:
        async with engine.begin() as connection:
            await connection.execute(insert(Summary).values(id=uuid.uuid4(), **row))
        with pytest.raises(IntegrityError):
            async with engine.begin() as connection:
                await connection.execute(insert(Summary).values(id=uuid.uuid4(), **row))

    with_database(migrated_database_url, work)


@pytest.mark.parametrize(
    ("column", "value"), [("language", "ja"), ("summary_text", "")], ids=["language", "empty"]
)
def test_c1_the_database_refuses_an_unknown_language_or_an_empty_summary(
    migrated_database_url: str, column: str, value: str
) -> None:
    row = {
        "id": uuid.uuid4(),
        "video_id": OTHER_VIDEO_ID,
        "language": "en",
        "configuration_key": "model=x;prompt=1;context=8192",
        "summary_text": "Text.",
        column: value,
    }

    async def work(engine: AsyncEngine) -> None:
        with pytest.raises(IntegrityError):
            async with engine.begin() as connection:
                await connection.execute(insert(Summary).values(**row))

    with_database(migrated_database_url, work)


def test_c2_another_configuration_or_language_is_another_variant(
    migrated_database_url: str,
) -> None:
    first_model = FakeChatModel(name="example:7b-q4")
    other_model = FakeChatModel(name="example:7b-q8", reply="Another variant.")
    chinese = CompletedTranscript(
        video_id=TRANSCRIPT.video_id,
        title="新加坡的雨",
        language="zh",
        segment_texts=["下了一周的雨。"],
    )

    async def work(engine: AsyncEngine) -> None:
        await summarise(engine, first_model)
        await summarise(engine, other_model)
        await summarise(engine, first_model, chinese)

        assert (first_model.calls, other_model.calls) == (2, 1)
        async with AsyncSession(engine) as session:
            count = await session.scalar(
                select(func.count())
                .select_from(Summary)
                .where(Summary.video_id == TRANSCRIPT.video_id)
            )
        assert count == 3

    with_database(migrated_database_url, work)


def test_c1_a_summary_stored_in_a_transaction_that_rolls_back_is_not_kept(
    migrated_database_url: str,
) -> None:
    """The job stores the summary with its fenced completion; a worker that lost its lease
    rolls that transaction back, and its summary goes with it."""

    class LeaseLost(Exception):
        pass

    model = FakeChatModel()

    async def work(engine: AsyncEngine) -> None:
        async with AsyncSession(engine) as session:
            with pytest.raises(LeaseLost):
                async with session.begin():
                    await store_summary(session, model, TRANSCRIPT, "A late summary.")
                    raise LeaseLost
        assert await stored_summaries(engine) == []

    with_database(migrated_database_url, work)


def test_c2_a_summary_of_a_replaced_transcript_is_not_reused(migrated_database_url: str) -> None:
    """Spec §17.5: summaries are kept per transcript version too, so a summary written from
    the old segments, even one stored late, is never taken for the new transcript's."""
    model = FakeChatModel()
    replaced = CompletedTranscript(
        video_id=TRANSCRIPT.video_id,
        title=TRANSCRIPT.title,
        language="en",
        segment_texts=["It rained all week.", "The reservoirs are nearly full."],
    )

    async def work(engine: AsyncEngine) -> None:
        await summarise(engine, model)
        async with AsyncSession(engine) as session:
            assert await find_summary(session, model, replaced) is None

        await summarise(engine, model, replaced)

        assert model.calls == 2

    with_database(migrated_database_url, work)


def test_c1_a_summary_belongs_to_a_video_and_goes_with_it(migrated_database_url: str) -> None:
    model = FakeChatModel()
    unknown_video = CompletedTranscript(
        video_id=uuid.uuid4(), title="Nowhere", language="en", segment_texts=["Text."]
    )

    async def work(engine: AsyncEngine) -> None:
        async with AsyncSession(engine) as session:
            with pytest.raises(IntegrityError):
                async with session.begin():
                    await store_summary(session, model, unknown_video, "A summary.")

        await summarise(engine, model)
        async with engine.begin() as connection:
            await connection.execute(delete(Video).where(Video.id == VIDEO_ID))
        assert await stored_summaries(engine) == []

    with_database(migrated_database_url, work)
