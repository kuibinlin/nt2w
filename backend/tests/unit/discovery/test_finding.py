"""WI-015 C3 and C4: which uploads a run discovers, and which sources it asks."""

from collections.abc import Sequence
from datetime import UTC, date, datetime

import pytest

from n2watch.discovery.finding import find_uploads, is_eligible
from n2watch.discovery.sources import LiveStatus, SourceUnavailable, Upload, UploadList
from n2watch.discovery.windows import Publication, SyncWindow

CHANNEL_ID = "UCtestchannel0000000000a"
WINDOW = SyncWindow(
    start=datetime(2026, 12, 4, 16, 0, tzinfo=UTC), end=datetime(2026, 12, 7, 12, 46, tzinfo=UTC)
)
INSIDE = Publication.exact(datetime(2026, 12, 6, 12, 0, tzinfo=UTC))


def upload(
    video_id: str,
    publication: Publication = INSIDE,
    *,
    is_short: bool = False,
    live_status: LiveStatus | None = None,
) -> Upload:
    return Upload(
        video_id, f"Video {video_id}", publication, is_short=is_short, live_status=live_status
    )


class FakeSource:
    def __init__(self, answer: UploadList | SourceUnavailable) -> None:
        self.answer = answer
        self.asked: list[tuple[str, datetime]] = []

    async def uploads_since(self, youtube_channel_id: str, since: datetime) -> UploadList:
        self.asked.append((youtube_channel_id, since))
        if isinstance(self.answer, SourceUnavailable):
            raise self.answer
        return self.answer


async def find(sources: Sequence[FakeSource], include_shorts: bool = False) -> list[str]:
    found = await find_uploads(sources, CHANNEL_ID, WINDOW, include_shorts=include_shorts)
    return [found_upload.youtube_video_id for found_upload in found]


async def test_c4_a_feed_that_reaches_back_is_enough() -> None:
    feed = FakeSource(UploadList([upload("AAAAAAAAAAA")], complete=True))
    history = FakeSource(UploadList([], complete=True))

    assert await find([feed, history]) == ["AAAAAAAAAAA"]
    assert feed.asked == [(CHANNEL_ID, WINDOW.start)]
    assert history.asked == []


async def test_c4_history_is_asked_when_the_feed_does_not_reach_back_and_the_feed_wins_ties() -> (
    None
):
    exact = Publication.exact(datetime(2026, 12, 5, 9, 0, tzinfo=UTC))
    feed = FakeSource(UploadList([upload("AAAAAAAAAAA", exact)], complete=False))
    history = FakeSource(
        UploadList(
            [
                upload("AAAAAAAAAAA", Publication.date_only(date(2026, 12, 5))),
                upload("BBBBBBBBBBB"),
            ],
            complete=True,
        )
    )

    found = await find_uploads([feed, history], CHANNEL_ID, WINDOW, include_shorts=False)

    assert [found_upload.youtube_video_id for found_upload in found] == [
        "AAAAAAAAAAA",
        "BBBBBBBBBBB",
    ]
    assert found[0].publication == exact
    assert history.asked == [(CHANNEL_ID, WINDOW.start)]


async def test_c4_history_is_asked_when_the_feed_fails() -> None:
    feed = FakeSource(SourceUnavailable("the feed answered HTTP 500"))
    history = FakeSource(UploadList([upload("BBBBBBBBBBB")], complete=True))

    assert await find([feed, history]) == ["BBBBBBBBBBB"]


@pytest.mark.parametrize(
    "history_answer",
    [SourceUnavailable("bot check"), UploadList([upload("BBBBBBBBBBB")], complete=False)],
)
async def test_c4_without_a_complete_list_the_run_fails(
    history_answer: UploadList | SourceUnavailable,
) -> None:
    feed = FakeSource(UploadList([upload("AAAAAAAAAAA")], complete=False))

    with pytest.raises(SourceUnavailable):
        await find([feed, FakeSource(history_answer)])


async def test_c3_only_eligible_uploads_are_found() -> None:
    feed = FakeSource(
        UploadList(
            [
                upload("AAAAAAAAAAA"),
                upload("BBBBBBBBBBB", is_short=True),
                upload("CCCCCCCCCCC", live_status=LiveStatus.UPCOMING),
                upload("DDDDDDDDDDD", Publication.exact(datetime(2026, 12, 8, tzinfo=UTC))),
            ],
            complete=True,
        )
    )

    assert await find([feed]) == ["AAAAAAAAAAA"]
    assert await find([feed], include_shorts=True) == ["AAAAAAAAAAA", "BBBBBBBBBBB"]


@pytest.mark.parametrize(
    ("live_status", "eligible"),
    [
        (None, True),
        (LiveStatus.WAS_LIVE, True),  # a finished stream with its recording
        (LiveStatus.UPCOMING, False),
        (LiveStatus.LIVE, False),
        (LiveStatus.POST_LIVE, False),  # ended, recording not ready
    ],
)
def test_c3_streams_are_taken_only_once_their_recording_is_available(
    live_status: LiveStatus | None, eligible: bool
) -> None:
    stream = upload("AAAAAAAAAAA", live_status=live_status)

    assert is_eligible(stream, WINDOW, include_shorts=False) is eligible


@pytest.mark.parametrize(("include_shorts", "eligible"), [(False, False), (True, True)])
def test_c3_shorts_are_excluded_unless_the_operator_includes_them(
    include_shorts: bool, eligible: bool
) -> None:
    short = upload("AAAAAAAAAAA", is_short=True)

    assert is_eligible(short, WINDOW, include_shorts=include_shorts) is eligible
