"""WI-018: the feed, the videos list and a video's details and transcript (spec §11, FR-10, FR-14).

What each user may see is tested in test_library_access.py; these tests read
what the first user of `two_user_library` sees, and how it is shaped.
"""

from datetime import UTC, date, datetime, timedelta
from http import HTTPStatus
from typing import Any

from nt2w.core.settings import Settings
from nt2w.transcription.joining import join_texts
from tests.integration.accounts_support import run_sql
from tests.integration.library.test_library_access import listed
from tests.integration.library_support import (
    FIRST_SEES,
    FIRSTS,
    FIRSTS_CHANNEL,
    FIRSTS_FAILED,
    MISSING_VIDEO,
    SHARED,
    SHARED_CHANNEL,
    SHARED_PROCESSING,
    SeededVideo,
    TwoUserLibrary,
    add_videos,
    assert_answered_as_missing,
)


def ok(response: Any) -> dict[str, Any]:
    assert response.status_code == HTTPStatus.OK, response.text
    body: dict[str, Any] = response.json()
    return body


# C3: order, window, filter and pages


def test_c3_the_feed_holds_the_last_seven_days_newest_first(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    now = datetime.now(UTC)
    two_days_ago_by_date = SeededVideo("twoDaysDate", FIRSTS_CHANNEL, "queued", "en")
    six_days_ago = SeededVideo("sixDaysAgo0", FIRSTS_CHANNEL, "ready", "en")
    eight_days_ago = SeededVideo("eightDays00", FIRSTS_CHANNEL, "ready", "en")
    nine_days_ago_by_date = SeededVideo("nineDaysDat", FIRSTS_CHANNEL, "queued", "en")
    add_videos(
        api_settings,
        [
            (two_days_ago_by_date, (now - timedelta(days=2)).date()),
            (six_days_ago, now - timedelta(days=6)),
            (eight_days_ago, now - timedelta(days=8)),
            (nine_days_ago_by_date, (now - timedelta(days=9)).date()),
        ],
    )
    first = two_user_library.first

    # A video known only by its date is in the feed by that date (ADR-0011).
    assert listed(first, "/feed") == [
        *FIRST_SEES,
        two_days_ago_by_date.youtube_video_id,
        six_days_ago.youtube_video_id,
    ]
    assert listed(first, "/videos") == [
        *FIRST_SEES,
        two_days_ago_by_date.youtube_video_id,
        six_days_ago.youtube_video_id,
        eight_days_ago.youtube_video_id,
        nine_days_ago_by_date.youtube_video_id,
    ]


def test_c3_a_video_known_only_by_its_date_is_placed_at_the_start_of_that_date(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    morning = SeededVideo("exactMornin", FIRSTS_CHANNEL, "queued", "en")
    date_only = SeededVideo("dateOnly000", FIRSTS_CHANNEL, "queued", "en")
    day_before = SeededVideo("dayBefore00", FIRSTS_CHANNEL, "queued", "en")
    add_videos(
        api_settings,
        [
            (date_only, date(2026, 1, 2)),
            (morning, datetime(2026, 1, 2, 0, 30, tzinfo=UTC)),
            (day_before, datetime(2026, 1, 1, 23, 30, tzinfo=UTC)),
        ],
    )
    first = two_user_library.first

    assert listed(first, "/videos")[-3:] == [
        morning.youtube_video_id,
        date_only.youtube_video_id,
        day_before.youtube_video_id,
    ]
    # Pages of one, so that a cursor holds the date-only video's place.
    assert listed(first, "/videos", page_size=1)[-3:] == listed(first, "/videos")[-3:]
    item = next(
        item
        for item in ok(first.get("/videos"))["items"]
        if item["youtube_video_id"] == date_only.youtube_video_id
    )
    assert item["published_at"] is None
    assert item["publication_date"] == "2026-01-02"
    assert item["publication_precision"] == "date"


def test_c3_the_videos_list_is_filtered_by_channel(two_user_library: TwoUserLibrary) -> None:
    first = two_user_library.first

    assert listed(first, "/videos", channel=FIRSTS_CHANNEL) == [
        FIRSTS.youtube_video_id,
        FIRSTS_FAILED.youtube_video_id,
    ]
    assert listed(first, "/videos", channel=SHARED_CHANNEL) == [
        SHARED.youtube_video_id,
        SHARED_PROCESSING.youtube_video_id,
    ]
    assert listed(first, "/videos", channel="not a channel") == []


def test_c3_a_malformed_cursor_and_a_page_size_out_of_bounds_are_refused(
    two_user_library: TwoUserLibrary,
) -> None:
    first = two_user_library.first
    for path in ("/feed", "/videos"):
        assert first.get(path, params={"cursor": "not-a-cursor"}).status_code == (
            HTTPStatus.BAD_REQUEST
        )
        for limit in (0, 101):
            assert first.get(path, params={"limit": limit}).status_code == (
                HTTPStatus.UNPROCESSABLE_CONTENT
            )


def test_c3_feed_items_carry_what_a_person_decides_by(two_user_library: TwoUserLibrary) -> None:
    first = two_user_library.first
    items = {item["youtube_video_id"]: item for item in ok(first.get("/feed"))["items"]}

    shared = items[SHARED.youtube_video_id]
    assert shared["title"] == f"Video {SHARED.youtube_video_id}"
    assert shared["channel"] == {
        "youtube_channel_id": SHARED_CHANNEL,
        "name": "Channel shared",
        "youtube_url": f"https://www.youtube.com/channel/{SHARED_CHANNEL}",
    }
    assert shared["youtube_url"] == f"https://www.youtube.com/watch?v={SHARED.youtube_video_id}"
    assert shared["processing_state"] == "ready"
    assert shared["summary"] == {"text": f"Summary of {SHARED.youtube_video_id}.", "language": "en"}
    assert items[SHARED_PROCESSING.youtube_video_id]["summary"] is None
    assert items[SHARED_PROCESSING.youtube_video_id]["processing_state"] == "queued"
    assert items[FIRSTS_FAILED.youtube_video_id]["processing_state"] == "failed"


# C4: one video, its state, summary and transcript


def test_c4_details_carry_metadata_state_and_summary(two_user_library: TwoUserLibrary) -> None:
    first = two_user_library.first

    details = ok(first.get(f"/videos/{FIRSTS.youtube_video_id}"))

    assert details["youtube_video_id"] == FIRSTS.youtube_video_id
    assert details["channel"]["youtube_channel_id"] == FIRSTS_CHANNEL
    assert details["duration_seconds"] == 600
    assert details["language"] == "zh"
    assert details["transcript_truncated"] is False
    assert details["processing_state"] == "ready"
    assert details["summary"]["text"] == f"Summary of {FIRSTS.youtube_video_id}."
    assert details["summary"]["language"] == "zh"
    published = datetime.fromisoformat(details["published_at"])
    assert published == two_user_library.published_at[FIRSTS.youtube_video_id]


def test_c4_the_processing_state_follows_the_transcript_the_job_and_the_summary(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    first = two_user_library.first

    def state(video: SeededVideo) -> str:
        details = ok(first.get(f"/videos/{video.youtube_video_id}"))
        state: str = details["processing_state"]
        return state

    assert state(SHARED_PROCESSING) == "queued"
    run_sql(
        api_settings, "UPDATE processing_jobs SET status = 'retry_wait' WHERE status = 'queued'"
    )
    assert state(SHARED_PROCESSING) == "queued"
    run_sql(
        api_settings, "UPDATE processing_jobs SET status = 'running' WHERE status = 'retry_wait'"
    )
    assert state(SHARED_PROCESSING) == "transcribing"
    run_sql(api_settings, "DELETE FROM processing_jobs WHERE status = 'running'")
    assert state(SHARED_PROCESSING) == "queued"

    assert state(FIRSTS_FAILED) == "failed"
    # A newer job, queued again after the failure, is what counts.
    run_sql(
        api_settings,
        "INSERT INTO processing_jobs "
        "(id, job_key, stage, status, video_id, attempts, fencing_token, created_at) "
        "SELECT gen_random_uuid(), job_key, stage, 'queued', video_id, 0, 0, "
        "now() + interval '1 second' "
        "FROM processing_jobs WHERE status = 'failed'",
    )
    assert state(FIRSTS_FAILED) == "queued"

    assert state(SHARED) == "ready"
    run_sql(api_settings, "DELETE FROM summaries")
    assert state(SHARED) == "summarising"

    # WI-032 C5: a summary that failed for good is said so, not "summarising" forever.
    shared_video = f"(SELECT id FROM videos WHERE youtube_video_id = '{SHARED.youtube_video_id}')"
    run_sql(
        api_settings,
        "INSERT INTO processing_jobs "
        "(id, job_key, stage, status, video_id, attempts, fencing_token, created_at) "
        f"SELECT gen_random_uuid(), 'summary-of-shared', 'summarise_video', 'failed', {shared_video}, "
        "3, 0, now()",
    )
    assert state(SHARED) == "summary_failed"
    listed = {item["youtube_video_id"]: item for item in ok(first.get("/feed"))["items"]}
    assert listed[SHARED.youtube_video_id]["processing_state"] == "summary_failed"
    # Queued again after the failure (rediscovery does so, within a bound): summarising again.
    run_sql(
        api_settings,
        "INSERT INTO processing_jobs "
        "(id, job_key, stage, status, video_id, attempts, fencing_token, created_at) "
        f"SELECT gen_random_uuid(), 'summary-of-shared', 'summarise_video', 'queued', {shared_video}, "
        "0, 0, now() + interval '1 second'",
    )
    assert state(SHARED) == "summarising"


def test_wi017_a_video_with_no_speech_is_shown_as_such_and_only_to_its_followers(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    """Not failed and not still summarising: it is done, with nothing to read."""
    music = SeededVideo("musicOnly00", FIRSTS_CHANNEL, "no_speech", "en")
    add_videos(api_settings, [(music, datetime.now(UTC) - timedelta(minutes=30))])
    first = two_user_library.first

    details = ok(first.get(f"/videos/{music.youtube_video_id}"))
    assert (details["processing_state"], details["summary"]) == ("no_speech", None)
    [listed_first] = ok(first.get("/feed"))["items"][:1]
    assert listed_first["youtube_video_id"] == music.youtube_video_id
    assert listed_first["processing_state"] == "no_speech"
    transcript = ok(first.get(f"/videos/{music.youtube_video_id}/transcript"))
    assert (transcript["paragraphs"], transcript["segments"]) == ([], [])

    # The second user does not follow its channel (AC-18).
    second = two_user_library.second
    assert music.youtube_video_id not in listed(second, "/feed")
    assert_answered_as_missing(
        second, f"/videos/{music.youtube_video_id}", f"/videos/{MISSING_VIDEO}"
    )


def test_c4_the_newest_summary_is_the_one_shown(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    run_sql(
        api_settings,
        "INSERT INTO summaries (id, video_id, language, configuration_key, summary_text, created_at) "
        "SELECT gen_random_uuid(), video_id, language, 'newer-configuration', 'The newer summary.', "
        "now() + interval '1 minute' FROM summaries "
        f"WHERE summary_text = 'Summary of {SHARED.youtube_video_id}.'",
    )
    first = two_user_library.first

    assert ok(first.get(f"/videos/{SHARED.youtube_video_id}"))["summary"]["text"] == (
        "The newer summary."
    )
    feed = ok(first.get("/feed"))["items"]
    assert feed[0]["summary"]["text"] == "The newer summary."


def test_c4_the_transcript_is_the_readable_text_and_the_timed_segments_in_order(
    two_user_library: TwoUserLibrary,
) -> None:
    first = two_user_library.first

    transcript = ok(first.get(f"/videos/{SHARED.youtube_video_id}/transcript"))

    assert transcript["language"] == "en"
    assert transcript["truncated"] is False
    assert transcript["paragraphs"] == [
        "Singapore has invested heavily in AI. Many Singaporean companies are adopting AI."
    ]
    assert (
        transcript["segments"]
        == [
            {
                "index": 0,
                "start_ms": 154_400,
                "end_ms": 159_800,
                "text": "Singapore has invested heavily in AI.",
                "playback_url": f"https://www.youtube.com/watch?v={SHARED.youtube_video_id}&t=151s",  # 3 s lead-in (AC-16)
            },
            {
                "index": 1,
                "start_ms": 159_800,
                "end_ms": 165_500,
                "text": "Many Singaporean companies are adopting AI.",
                "playback_url": f"https://www.youtube.com/watch?v={SHARED.youtube_video_id}&t=156s",
            },
        ]
    )


def test_c4_a_video_without_a_complete_transcript_has_no_text_and_no_segments(
    two_user_library: TwoUserLibrary,
) -> None:
    first = two_user_library.first
    for video in (SHARED_PROCESSING, FIRSTS_FAILED):
        transcript = ok(first.get(f"/videos/{video.youtube_video_id}/transcript"))
        assert transcript["paragraphs"] == []
        assert transcript["segments"] == []


def test_c4_text_from_youtube_and_the_recogniser_is_returned_as_stored_data(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    markup = '<script>alert("x")</script> & <b>bold</b>'
    run_sql(api_settings, f"UPDATE videos SET title = '{markup}'")
    run_sql(api_settings, f"UPDATE transcript_segments SET text = '{markup}'")
    run_sql(api_settings, f"UPDATE summaries SET summary_text = '{markup}'")
    first = two_user_library.first

    details = first.get(f"/videos/{SHARED.youtube_video_id}")
    transcript = ok(first.get(f"/videos/{SHARED.youtube_video_id}/transcript"))

    assert details.headers["content-type"] == "application/json"
    assert details.json()["title"] == markup
    assert details.json()["summary"]["text"] == markup
    assert transcript["segments"][0]["text"] == markup
    assert ok(first.get("/feed"))["items"][0]["title"] == markup


def test_c4_a_long_transcript_reads_in_paragraphs_holding_exactly_the_stored_full_text(
    two_user_library: TwoUserLibrary, api_settings: Settings
) -> None:
    """FR-10: the readable text is the segments' words, only broken into paragraphs."""
    english = [f"Sentence number {number}." for number in range(6)]
    chinese = [f"第{number}句。" for number in range(6)]
    for texts, video in ((english, SHARED), (chinese, FIRSTS)):
        run_sql(
            api_settings,
            "DELETE FROM transcript_segments WHERE video_id = "
            f"(SELECT id FROM videos WHERE youtube_video_id = '{video.youtube_video_id}')",
        )
        for index, text in enumerate(texts):
            run_sql(
                api_settings,
                "INSERT INTO transcript_segments "
                "(video_id, segment_index, start_ms, end_ms, text, tokens) "
                f"SELECT id, {index}, {index * 1000}, {index * 1000 + 900}, '{text}', '[]' "
                f"FROM videos WHERE youtube_video_id = '{video.youtube_video_id}'",
            )
        full_text = join_texts(texts)
        run_sql(
            api_settings,
            f"UPDATE videos SET full_transcript = '{full_text}' "
            f"WHERE youtube_video_id = '{video.youtube_video_id}'",
        )

        transcript = ok(two_user_library.first.get(f"/videos/{video.youtube_video_id}/transcript"))

        assert transcript["paragraphs"] == [join_texts(texts[:5]), texts[5]]
        assert join_texts(transcript["paragraphs"]) == full_text
