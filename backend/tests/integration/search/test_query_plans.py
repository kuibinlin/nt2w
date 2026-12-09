"""WI-020 C8: the search's query can be answered from the trigram indexes (spec §17.6).

An expression index is used only by a query that repeats its expression
exactly, so a drift between search/expressions.py, search/tables.py and the
migration would silently turn every search into a full scan. With sequential
scans priced out, the plan shows whether the indexes fit the query. Whether
PostgreSQL prefers them on real data is measured separately
(tests/performance/search_query_plans.py, evidence in the work item).
"""

from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.search.service import Search, find_videos
from tests.integration.search.conftest import TIMEZONE, Library, database


async def test_c8_a_search_of_three_characters_or_more_can_read_every_trigram_index(
    library: Library,
) -> None:
    channel = await library.add_channel()
    await library.add_video(channel, title="Singapore", transcript=["Singapore"], summary="x")
    statements: list[tuple[str, Any]] = []

    async with database(library.database_url) as engine:

        @event.listens_for(engine.sync_engine, "before_cursor_execute")
        def remember(
            connection: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
        ) -> None:
            statements.append((statement, parameters))

        async with AsyncSession(engine) as session:
            await find_videos(
                session, library.user_id, Search("singapore"), TIMEZONE, 21, None, 10_000
            )
        event.remove(engine.sync_engine, "before_cursor_execute", remember)

        (matching_statement, parameters) = next(
            (statement, parameters) for statement, parameters in statements if "UNION" in statement
        )
        async with engine.connect() as connection:
            await connection.exec_driver_sql("SET enable_seqscan = off")
            plan = "\n".join(
                row[0]
                for row in await connection.exec_driver_sql(
                    "EXPLAIN " + matching_statement, parameters
                )
            )

    for index in (
        "ix_videos_search_transcript",
        "ix_videos_search_title",
        "ix_summaries_search_summary",
    ):
        assert index in plan


async def test_wi030_a_search_too_short_for_the_indexes_scans_only_the_users_videos(
    library: Library,
) -> None:
    """WI-030 C8: the texts compared are those of videos reached through the user's channels.

    Not every video's text, with the user's kept afterwards: that scan grows
    with the whole library (the timings are in WI-030's Evidence).
    """
    channel = await library.add_channel()
    await library.add_video(channel, title="zq", transcript=["zq"], summary="zq")
    statements: list[tuple[str, Any]] = []

    async with database(library.database_url) as engine:

        @event.listens_for(engine.sync_engine, "before_cursor_execute")
        def remember(
            connection: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
        ) -> None:
            statements.append((statement, parameters))

        async with AsyncSession(engine) as session:
            await find_videos(session, library.user_id, Search("zq"), TIMEZONE, 21, None, 10_000)
        event.remove(engine.sync_engine, "before_cursor_execute", remember)

        (matching_statement, parameters) = next(
            (statement, parameters)
            for statement, parameters in statements
            if "searchable_transcript LIKE" in statement
        )
        async with engine.connect() as connection:
            await connection.exec_driver_sql("SET enable_seqscan = off")
            plan = (
                await connection.exec_driver_sql(
                    "EXPLAIN (FORMAT JSON) " + matching_statement, parameters
                )
            ).scalar_one()

    comparing_transcripts = [
        node
        for node in _plan_nodes(plan[0]["Plan"])
        if "searchable_transcript" in node.get("Filter", "")
    ]
    assert comparing_transcripts, plan
    assert {node.get("Index Name") for node in comparing_transcripts} == {"ix_videos_channel_id"}


def _plan_nodes(node: dict[str, Any]) -> list[dict[str, Any]]:
    return [node] + [child for plan in node.get("Plans", []) for child in _plan_nodes(plan)]
