"""WI-030 C8: the feed and the videos list find each video's newest processing job through an index.

Without an index, the newest `process_video` job of every video on the page
is found by reading the whole jobs table. On the load test's synthetic data
(30,000 videos and 40 days of job history, 324,000 jobs) that made each list
take 300 ms on an idle database and seconds under load. With sequential scans
priced out, the plan shows whether an index fits that lookup; whether
PostgreSQL prefers it on real data is measured by the load test.
"""

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.core.database import create_database_engine
from nt2w.core.settings import Settings
from nt2w.library import service

ListVideos = Callable[[AsyncSession, uuid.UUID], Awaitable[Any]]


async def _feed(session: AsyncSession, user_id: uuid.UUID) -> Any:
    return await service.list_feed(session, user_id, datetime.now(UTC), 21, None)


async def _videos(session: AsyncSession, user_id: uuid.UUID) -> Any:
    return await service.list_videos(session, user_id, 21, None)


@pytest.mark.parametrize("list_videos", [_feed, _videos], ids=["feed", "videos"])
async def test_c8_a_list_reads_each_videos_newest_processing_job_through_an_index(
    migrated_database_url: str, list_videos: ListVideos
) -> None:
    engine = create_database_engine(Settings(database_url=SecretStr(migrated_database_url)))
    statements: list[tuple[str, Any]] = []

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def remember(
        connection: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        statements.append((statement, parameters))

    try:
        async with AsyncSession(engine) as session:
            await list_videos(session, uuid.uuid4())
        event.remove(engine.sync_engine, "before_cursor_execute", remember)
        (list_statement, parameters) = next(
            (statement, parameters)
            for statement, parameters in statements
            if "processing_jobs" in statement
        )
        async with engine.connect() as connection:
            await connection.exec_driver_sql("SET enable_seqscan = off")
            plan = "\n".join(
                row[0]
                for row in await connection.exec_driver_sql("EXPLAIN " + list_statement, parameters)
            )
    finally:
        await engine.dispose()

    assert "Seq Scan on processing_jobs" not in plan, plan
    assert "ix_processing_jobs_video_id_stage" in plan, plan
