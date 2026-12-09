"""WI-020: literal, case-insensitive substring search on a real PostgreSQL (FR-12, FR-13, spec §17.6).

The text a video is found by and the places shown in it both come from the
database's normalisation, so these tests run against it.
"""

import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text

from nt2w.core.pagination import ListPosition
from nt2w.search.matching import TextRun
from nt2w.search.service import SearchTimedOut, VideoResult
from tests.integration.search.conftest import Library, database


def highlighted(runs: tuple[TextRun, ...] | None) -> list[str]:
    return [run.text for run in runs or () if run.highlighted]


def joined(runs: tuple[TextRun, ...]) -> str:
    return "".join(run.text for run in runs)


async def found_titles(library: Library, typed: str) -> set[str | None]:
    return {joined(video.title) if video.title else None for video in await library.search(typed)}


@pytest.mark.parametrize("typed", ["sing", "SING", "Sing"])
async def test_ac12_sing_in_any_case_matches_every_word_containing_it(
    library: Library, typed: str
) -> None:
    """AC-12, and FR-12's table: substring matching is intentional (missing, using)."""
    channel = await library.add_channel()
    for word in ["Singapore", "Singaporean", "SINGAPORE", "singing", "missing", "using"]:
        await library.add_video(channel, title=word, transcript=[f"We talked about {word}."])
    await library.add_video(channel, title="新加坡", transcript=["我们去了新加坡。"])

    assert await found_titles(library, typed) == {
        "Singapore",
        "Singaporean",
        "SINGAPORE",
        "singing",
        "missing",
        "using",
    }


async def test_ac12_a_longer_word_and_a_phrase_match_literally(library: Library) -> None:
    """FR-12's table: `Singapore` matches Singaporean, `AI Singapore` matches, and no translation."""
    channel = await library.add_channel()
    await library.add_video(channel, title="one", transcript=["Singaporean food."])
    await library.add_video(channel, title="two", transcript=["Welcome to AI Singapore."])
    await library.add_video(channel, title="three", transcript=["新加坡政府"])

    assert await found_titles(library, "Singapore") == {"one", "two"}
    assert await found_titles(library, "AI Singapore") == {"two"}
    assert await found_titles(library, "AI  Singapore") == set()  # internal whitespace is literal


async def test_ac13_a_chinese_phrase_matches_chinese_text_containing_it(library: Library) -> None:
    """AC-13."""
    channel = await library.add_channel()
    await library.add_video(
        channel, title="zh", transcript=["新加坡政府宣布了新的计划。"], language="zh"
    )
    await library.add_video(channel, title="other", transcript=["马来西亚政府。"], language="zh")

    (video,) = await library.search("新加坡")

    assert video.transcript.occurrence_count == 1
    assert highlighted(video.transcript.places[0].runs) == ["新加坡"]
    assert joined(video.transcript.places[0].runs) == "新加坡政府宣布了新的计划。"


async def test_ac14_a_phrase_split_across_two_segments_is_found_and_links_to_the_first(
    library: Library,
) -> None:
    """AC-14: in English (joined with a space) and in Mandarin (joined with none)."""
    channel = await library.add_channel()
    english = await library.add_video(
        channel, transcript=["Opening words.", "We met at AI", "Singapore last week."]
    )
    mandarin = await library.add_video(
        channel, transcript=["开场。", "我们去了新", "加坡政府。"], language="zh"
    )

    (english_result,) = [v for v in await library.search("ai singapore") if v.id == english]
    (mandarin_result,) = [v for v in await library.search("新加坡政府") if v.id == mandarin]

    for result in (english_result, mandarin_result):
        (place,) = result.transcript.places
        assert (place.segment_index, place.start_ms) == (1, 10_000)
    assert highlighted(english_result.transcript.places[0].runs) == ["AI Singapore"]
    assert highlighted(mandarin_result.transcript.places[0].runs) == ["新加坡政府"]


async def test_no_phrase_is_found_across_two_videos(library: Library) -> None:
    """FR-12: videos are never joined to each other."""
    channel = await library.add_channel()
    await library.add_video(channel, transcript=["It ends with AI"])
    await library.add_video(channel, transcript=["Singapore starts this one."])

    assert await library.search("AI Singapore") == []


@pytest.mark.parametrize(
    ("typed", "matching", "not_matching"),
    [
        ("100%", "We are 100% sure.", "We are 100 percent sure."),
        ("%", "Up 5% today.", "Up five today."),
        ("a_c", "The name a_c here.", "The name abc here."),
        ("_", "snake_case", "snake case"),
        ("\\", "a back\\slash", "a slash"),
        ("\\%", "literally \\% here", "literally % here"),
        ("[a-z]*", "the [a-z]* pattern", "the abc pattern"),
        ("'; DROP TABLE videos; --", "said '; DROP TABLE videos; -- loudly", "said nothing"),
    ],
    ids=[
        "percent-sign",
        "percent-alone",
        "underscore",
        "underscore-alone",
        "backslash",
        "backslash-percent",
        "regex",
        "sql",
    ],
)
async def test_ac15_wildcards_and_punctuation_are_taken_literally(
    library: Library, typed: str, matching: str, not_matching: str
) -> None:
    """AC-15: the search is a substring, never a pattern or a statement."""
    channel = await library.add_channel()
    await library.add_video(channel, title="matching", transcript=[matching])
    await library.add_video(channel, title="not matching", transcript=[not_matching])

    assert await found_titles(library, typed) == {"matching"}


async def test_c4_text_that_looks_like_html_comes_back_as_plain_text(library: Library) -> None:
    """C4: runs of text, never markup; the page renders them as text nodes."""
    channel = await library.add_channel()
    await library.add_video(
        channel,
        title="<b>sing</b>",
        transcript=["<script>alert(1)</script> sing <img src=x onerror=alert(1)>"],
        summary="<iframe>sing</iframe>",
    )

    (video,) = await library.search("sing")

    assert joined(video.title or ()) == "<b>sing</b>"
    assert joined(video.transcript.places[0].runs) == (
        "<script>alert(1)</script> sing <img src=x onerror=alert(1)>"
    )
    assert joined(video.summary_excerpt or ()) == "<iframe>sing</iframe>"


async def test_c5_a_title_or_summary_match_is_video_level_with_no_invented_time(
    library: Library,
) -> None:
    """C5, OD-20."""
    channel = await library.add_channel()
    by_title = await library.add_video(channel, title="Singapore today", transcript=["Nothing."])
    by_summary = await library.add_video(
        channel, title="Weather", transcript=["Rain."], summary="Rain fell in Singapore."
    )
    no_transcript_yet = await library.add_video(channel, title="Singapore tomorrow")

    results = {video.id: video for video in await library.search("singapore")}

    assert set(results) == {by_title, by_summary, no_transcript_yet}
    assert results[by_title].title_matches
    assert highlighted(results[by_title].title) == ["Singapore"]
    assert results[by_summary].summary_excerpt is not None
    assert highlighted(results[by_summary].summary_excerpt) == ["Singapore"]
    assert not results[by_summary].title_matches
    for video in results.values():
        assert video.transcript.places == ()
        assert video.transcript.occurrence_count == 0


@pytest.mark.parametrize("typed", ["zq", "Q", "政"], ids=["two", "one", "one-han"])
async def test_wi030_a_search_too_short_for_the_indexes_finds_transcripts_titles_and_summaries(
    library: Library, typed: str
) -> None:
    """WI-030 C8: under three characters the texts are scanned, not indexed; they match alike."""
    channel = await library.add_channel()
    await library.add_video(channel, title="by transcript", transcript=["a zq 政 b"])
    await library.add_video(channel, title="zq 政 in the title", transcript=["Nothing."])
    await library.add_video(channel, title="by summary", transcript=["Rain."], summary="zq 政")
    await library.add_video(channel, title="no transcript yet, zq 政")
    await library.add_video(channel, title="nowhere", transcript=["Rain."], summary="Sun.")

    assert await found_titles(library, typed) == {
        "by transcript",
        "zq 政 in the title",
        "by summary",
        "no transcript yet, zq 政",
    }


async def test_unicode_is_compared_in_nfc(library: Library) -> None:
    """OD-19: an accent typed as one character matches the same accent stored as two, and back."""
    channel = await library.add_channel()
    await library.add_video(channel, title="decomposed", transcript=["Un café noir."])
    await library.add_video(channel, title="composed", transcript=["Un café au lait."])

    assert await found_titles(library, "CAFÉ") == {"decomposed", "composed"}
    assert await found_titles(library, "café") == {"decomposed", "composed"}


async def test_c2_videos_come_newest_first_in_pages_that_never_repeat_or_skip(
    library: Library,
) -> None:
    """C2: 25 videos, some published at the same moment and some known only by date."""
    channel = await library.add_channel()
    start = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    expected: list[tuple[datetime, str]] = []
    for n in range(25):
        published_at = start + timedelta(hours=n // 3)  # three videos share each moment
        video_id = await library.add_video(
            channel, transcript=[f"sing {n}"], published_at=published_at
        )
        expected.append((published_at, str(video_id)))
    date_only = await library.add_video(
        channel, transcript=["sing"], published_at=None, publication_date=date(2026, 11, 30)
    )

    seen: list[VideoResult] = []
    after: ListPosition | None = None
    while True:
        page = await library.search("sing", limit=10, after=after)
        seen.extend(page)
        if len(page) < 10:
            break
        after = ListPosition(page[-1].publication_time, page[-1].id)

    expected.sort(reverse=True)
    assert [str(video.id) for video in seen] == [video_id for _, video_id in expected] + [
        str(date_only)
    ]


async def test_c3_places_in_a_video_are_in_time_order_and_every_occurrence_is_counted(
    library: Library,
) -> None:
    """C3: the count says how many times the search was said; places are capped."""
    channel = await library.add_channel()
    await library.add_video(
        channel, transcript=[f"sing and sing again, part {n}." for n in range(40)]
    )

    (video,) = await library.search("sing")

    assert video.transcript.occurrence_count == 80
    starts = [place.start_ms for place in video.transcript.places]
    assert starts == sorted(starts)
    assert len(starts) == 20


async def test_c7_filters_narrow_by_channel_and_by_publication_date(library: Library) -> None:
    """C7: dates are the user's (Singapore, UTC+8): 23:30 UTC on 1 Dec is 2 Dec there."""
    news = await library.add_channel("News")
    music = await library.add_channel("Music")
    await library.add_video(
        news,
        title="news late 1 Dec UTC",
        transcript=["sing"],
        published_at=datetime(2026, 12, 1, 23, 30, tzinfo=UTC),
    )
    await library.add_video(
        news,
        title="news 4 Dec",
        transcript=["sing"],
        published_at=datetime(2026, 12, 4, 3, 0, tzinfo=UTC),
    )
    await library.add_video(
        news,
        title="news date only 3 Dec",
        transcript=["sing"],
        published_at=None,
        publication_date=date(2026, 12, 3),
    )
    await library.add_video(
        music,
        title="music 2 Dec",
        transcript=["sing"],
        published_at=datetime(2026, 12, 2, 3, 0, tzinfo=UTC),
    )
    (news_id,) = {v.youtube_channel_id for v in await library.search("news 4 dec")}

    by_channel = await library.search("sing", channel=news_id)
    by_dates = await library.search(
        "sing", published_from=date(2026, 12, 2), published_to=date(2026, 12, 3)
    )

    assert {joined(v.title or ()) for v in by_channel} == {
        "news late 1 Dec UTC",
        "news 4 Dec",
        "news date only 3 Dec",
    }
    assert {joined(v.title or ()) for v in by_dates} == {
        "news late 1 Dec UTC",
        "news date only 3 Dec",
        "music 2 Dec",
    }
    assert await library.search("sing", channel="UC" + "x" * 22) == []


async def test_c6_a_search_that_runs_past_its_time_limit_stops(library: Library) -> None:
    """C6: the limit is a statement timeout; here the search waits on a lock until it passes."""
    channel = await library.add_channel()
    await library.add_video(channel, transcript=["sing"])
    locked = asyncio.Event()
    release = asyncio.Event()

    async def hold_the_videos_table() -> None:
        async with database(library.database_url) as engine, engine.begin() as connection:
            await connection.execute(text("LOCK TABLE videos IN ACCESS EXCLUSIVE MODE"))
            locked.set()
            await release.wait()

    holder = asyncio.create_task(hold_the_videos_table())
    await locked.wait()
    try:
        with pytest.raises(SearchTimedOut):
            await library.search("sing", timeout_ms=200)
    finally:
        release.set()
        await holder

    assert len(await library.search("sing")) == 1
