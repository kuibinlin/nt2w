"""WI-015 C1: the RSS source reads a channel's feed safely, and says when its list reaches back far enough.

The feed below is synthetic, shaped like YouTube's Atom feed (video IDs,
titles and times made up).
"""

from datetime import UTC, date, datetime

import httpx2
import pytest

from n2watch.discovery.feed import (
    FEED_ATTEMPTS,
    FEED_RETRY_PAUSE_SECONDS,
    MAX_FEED_BYTES,
    YouTubeFeed,
    parse_feed,
)
from n2watch.discovery.sources import SourceUnavailable

CHANNEL_ID = "UCtestchannel0000000000a"


def entry(video_id: str, published: str, title: str = "A video", shorts: bool = False) -> str:
    path = f"shorts/{video_id}" if shorts else f"watch?v={video_id}"
    return f"""
 <entry>
  <id>yt:video:{video_id}</id>
  <yt:videoId>{video_id}</yt:videoId>
  <yt:channelId>{CHANNEL_ID}</yt:channelId>
  <title>{title}</title>
  <link rel="alternate" href="https://www.youtube.com/{path}"/>
  <author><name>Test channel</name></author>
  <published>{published}</published>
  <updated>2026-12-07T13:00:00+00:00</updated>
  <media:group><media:title>{title}</media:title></media:group>
 </entry>"""


def feed(*entries: str) -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"
      xmlns:media="http://search.yahoo.com/mrss/"
      xmlns="http://www.w3.org/2005/Atom">
 <link rel="self" href="https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"/>
 <id>yt:channel:{CHANNEL_ID[2:]}</id>
 <yt:channelId>{CHANNEL_ID[2:]}</yt:channelId>
 <title>Test channel</title>
 {"".join(entries)}
</feed>""".encode()


def test_c1_entries_become_uploads_with_exact_times() -> None:
    uploads = parse_feed(
        feed(
            entry("AAAAAAAAAAA", "2026-12-07T10:00:00+00:00", "Q&amp;A: 新加坡"),
            entry("BBBBBBBBBBB", "2026-12-06T23:30:00+08:00"),
        )
    )

    assert [upload.youtube_video_id for upload in uploads] == ["AAAAAAAAAAA", "BBBBBBBBBBB"]
    assert uploads[0].title == "Q&A: 新加坡"
    assert uploads[0].publication.published_at == datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
    assert uploads[1].publication.publication_date == date(2026, 12, 6)
    assert uploads[1].publication.published_at == datetime(2026, 12, 6, 15, 30, tzinfo=UTC)
    assert uploads[0].live_status is None  # the feed never says


def test_c1_a_short_is_marked_by_its_link() -> None:
    [short, video] = parse_feed(
        feed(
            entry("AAAAAAAAAAA", "2026-12-07T10:00:00+00:00", shorts=True),
            entry("BBBBBBBBBBB", "2026-12-07T09:00:00+00:00"),
        )
    )

    assert short.is_short and not video.is_short


@pytest.mark.parametrize(
    "bad_entry",
    [
        entry("not-an-id", "2026-12-07T10:00:00+00:00"),
        entry("AAAAAAAAAAA/../x", "2026-12-07T10:00:00+00:00"),
        entry("AAAAAAAAAAA", "yesterday"),
        entry("AAAAAAAAAAA", "2026-12-07T10:00:00"),  # no zone: not an exact moment
        entry("AAAAAAAAAAA", ""),
    ],
)
def test_c1_an_entry_without_a_valid_id_or_time_is_left_out(bad_entry: str) -> None:
    uploads = parse_feed(feed(bad_entry, entry("BBBBBBBBBBB", "2026-12-07T09:00:00+00:00")))

    assert [upload.youtube_video_id for upload in uploads] == ["BBBBBBBBBBB"]


def test_c1_a_document_type_declaration_is_refused() -> None:
    billion_laughs = b"""<?xml version="1.0"?>
<!DOCTYPE feed [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>
<feed xmlns="http://www.w3.org/2005/Atom"><title>&b;</title></feed>"""

    with pytest.raises(SourceUnavailable, match="document type"):
        parse_feed(billion_laughs)


def test_c1_a_document_type_declaration_is_refused_in_any_encoding() -> None:
    in_utf16 = """<?xml version="1.0" encoding="UTF-16"?>
<!DOCTYPE feed [<!ENTITY a "aaaaaaaaaa">]>
<feed xmlns="http://www.w3.org/2005/Atom"><title>&a;</title></feed>""".encode("utf-16")

    with pytest.raises(SourceUnavailable, match="document type"):
        parse_feed(in_utf16)


def test_c1_an_external_entity_is_refused() -> None:
    external = b"""<?xml version="1.0"?>
<!DOCTYPE feed [<!ENTITY secret SYSTEM "file:///etc/passwd">]>
<feed xmlns="http://www.w3.org/2005/Atom"><title>&secret;</title></feed>"""

    with pytest.raises(SourceUnavailable):
        parse_feed(external)


@pytest.mark.parametrize(
    "document",
    [b"", b"<feed", b"<html><body>Sorry</body></html>", b"\xff\xfe not xml"],
)
def test_c1_something_that_is_not_an_atom_feed_is_refused(document: bytes) -> None:
    with pytest.raises(SourceUnavailable):
        parse_feed(document)


class FakeFeedServer:
    """YouTube's feed address: gives its answers in turn, the last one from then on."""

    def __init__(self, *answers: httpx2.Response | Exception) -> None:
        self._answers = list(answers)
        self.requests: list[httpx2.Request] = []
        self.pauses: list[float] = []

    def respond(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        answer = self._answers.pop(0) if len(self._answers) > 1 else self._answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def pause(self, seconds: float) -> None:
        self.pauses.append(seconds)

    def feed(self) -> YouTubeFeed:
        return YouTubeFeed(
            timeout_seconds=5, transport=httpx2.MockTransport(self.respond), pause=self.pause
        )


def source(answer: httpx2.Response | Exception) -> tuple[YouTubeFeed, list[httpx2.Request]]:
    server = FakeFeedServer(answer)
    return server.feed(), server.requests


SINCE = datetime(2026, 12, 4, 16, 0, tzinfo=UTC)


async def test_c1_the_feed_is_asked_for_by_channel_id_and_reaches_back_when_its_oldest_is_older() -> (
    None
):
    youtube_feed, requests = source(
        httpx2.Response(
            200,
            content=feed(
                entry("AAAAAAAAAAA", "2026-12-07T10:00:00+00:00"),
                entry("BBBBBBBBBBB", "2026-12-01T10:00:00+00:00"),
            ),
        )
    )

    listing = await youtube_feed.uploads_since(CHANNEL_ID, SINCE)

    assert [upload.youtube_video_id for upload in listing.uploads] == ["AAAAAAAAAAA"]
    assert listing.complete
    assert str(requests[0].url) == (
        f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"
    )
    assert requests[0].headers["Accept-Encoding"] == "identity"  # the size cap counts parsed bytes


async def test_c4_a_feed_whose_oldest_entry_is_inside_the_window_is_not_complete() -> None:
    youtube_feed, _ = source(
        httpx2.Response(200, content=feed(entry("AAAAAAAAAAA", "2026-12-05T10:00:00+00:00")))
    )

    listing = await youtube_feed.uploads_since(CHANNEL_ID, SINCE)

    assert len(listing.uploads) == 1
    assert not listing.complete


@pytest.mark.parametrize(
    "answer",
    [
        httpx2.Response(404),
        httpx2.Response(500),
        httpx2.Response(200, content=b"x" * (MAX_FEED_BYTES + 1)),
        httpx2.ConnectError("refused"),
        httpx2.ReadTimeout("slow"),
    ],
)
async def test_c1_a_feed_that_cannot_be_read_is_unavailable(
    answer: httpx2.Response | Exception,
) -> None:
    youtube_feed, _ = source(answer)

    with pytest.raises(SourceUnavailable):
        await youtube_feed.uploads_since(CHANNEL_ID, SINCE)


async def test_a_server_error_is_asked_again_after_a_pause_and_the_answer_then_is_read() -> None:
    server = FakeFeedServer(
        httpx2.Response(503),
        httpx2.Response(200, content=feed(entry("AAAAAAAAAAA", "2026-12-07T10:00:00+00:00"))),
    )

    listing = await server.feed().uploads_since(CHANNEL_ID, SINCE)

    assert [upload.youtube_video_id for upload in listing.uploads] == ["AAAAAAAAAAA"]
    assert len(server.requests) == 2
    assert server.pauses == [FEED_RETRY_PAUSE_SECONDS]


async def test_a_feed_that_keeps_answering_a_server_error_is_unavailable() -> None:
    server = FakeFeedServer(httpx2.Response(503))

    with pytest.raises(SourceUnavailable, match="HTTP 503"):
        await server.feed().uploads_since(CHANNEL_ID, SINCE)

    assert len(server.requests) == FEED_ATTEMPTS == 3
    assert len(server.pauses) == FEED_ATTEMPTS - 1


@pytest.mark.parametrize(
    "answer",
    [httpx2.Response(404), httpx2.Response(429), httpx2.ReadTimeout("slow")],
)
async def test_an_answer_that_asking_again_at_once_would_not_change_is_not_asked_again(
    answer: httpx2.Response | Exception,
) -> None:
    server = FakeFeedServer(answer)

    with pytest.raises(SourceUnavailable):
        await server.feed().uploads_since(CHANNEL_ID, SINCE)

    assert len(server.requests) == 1
    assert server.pauses == []
