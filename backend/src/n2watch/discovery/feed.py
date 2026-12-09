"""A channel's recent uploads from its YouTube RSS feed: exact publication times, few entries.

The feed is an Atom document that YouTube serves for every channel. It lists
only the latest uploads, so its list is complete only when its oldest entry
is older than the moment asked about; otherwise discovery asks yt-dlp.

YouTube answers a good part of the requests for a feed with a passing server
error (HTTP 503 for 10 of 28 on 2026-12-09), and answers the same request a
moment later. So after a server error the feed is asked for again, a few
times, before it counts as unavailable: yt-dlp's walk takes far longer than
the pauses.

The document comes from outside, so it is parsed with care. The standard
library's parser (expat) does not fetch external entities or DTDs, and since
expat 2.4.1 it limits the expansion of internal entities (billion laughs).
On top of that the parser stops at a document type declaration, in whatever
encoding, since a feed has none; and the body is asked for uncompressed and
capped in size before parsing. defusedxml is not in the specification's
dependencies and is not needed for this.

Not run against YouTube (WI-015): the feed's address and element names are
YouTube's public format; that Shorts link to `/shorts/` is as reported, not
observed here.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime
from xml.etree import ElementTree

import httpx2
import structlog

from n2watch.discovery.sources import SourceUnavailable, Upload, UploadList
from n2watch.discovery.windows import Publication
from n2watch.download.video_ids import is_video_id

logger = structlog.stdlib.get_logger(__name__)

FEED_URL = "https://www.youtube.com/feeds/videos.xml"

# A feed of 15 entries is about 40 KB; anything far larger is not a feed.
MAX_FEED_BYTES = 1024 * 1024

# How often a feed is asked for in all while YouTube answers with a server
# error, and how long to wait in between.
FEED_ATTEMPTS = 3
FEED_RETRY_PAUSE_SECONDS = 1.0

_ATOM = "{http://www.w3.org/2005/Atom}"
_YOUTUBE = "{http://www.youtube.com/xml/schemas/2015}"
_SHORTS_PREFIX = "https://www.youtube.com/shorts/"


class _ServerError(SourceUnavailable):
    """YouTube answered with a server error: asking again in a moment may work."""


class YouTubeFeed:
    """The RSS source. Asks YouTube once per call, and again after a server error."""

    def __init__(
        self,
        timeout_seconds: float,
        transport: httpx2.AsyncBaseTransport | None = None,
        pause: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._timeout = httpx2.Timeout(timeout_seconds)
        self._transport = transport
        self._pause = pause

    async def uploads_since(self, youtube_channel_id: str, since: datetime) -> UploadList:
        uploads = parse_feed(await self._fetch(youtube_channel_id))
        reaches_back = any(upload.publication.latest_possible < since for upload in uploads)
        recent = [upload for upload in uploads if upload.publication.latest_possible >= since]
        return UploadList(recent, complete=reaches_back)

    async def _fetch(self, youtube_channel_id: str) -> bytes:
        # trust_env=False: no proxy or credentials from the environment.
        async with httpx2.AsyncClient(
            transport=self._transport, timeout=self._timeout, trust_env=False
        ) as client:
            for _ in range(FEED_ATTEMPTS - 1):
                try:
                    return await _read(client, youtube_channel_id)
                except _ServerError:
                    await self._pause(FEED_RETRY_PAUSE_SECONDS)
            return await _read(client, youtube_channel_id)


async def _read(client: httpx2.AsyncClient, youtube_channel_id: str) -> bytes:
    """The channel's feed document, from one request.

    Raises:
        SourceUnavailable: YouTube did not answer with a feed; `_ServerError`
            when its answer was a server error.
    """
    try:
        async with client.stream(
            "GET",
            FEED_URL,
            params={"channel_id": youtube_channel_id},
            # Uncompressed, so that the size cap counts what is parsed.
            headers={"Accept-Encoding": "identity"},
        ) as response:
            if response.is_server_error:
                raise _ServerError(f"the feed answered HTTP {response.status_code}")
            if not response.is_success:
                raise SourceUnavailable(f"the feed answered HTTP {response.status_code}")
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > MAX_FEED_BYTES:
                    raise SourceUnavailable("the feed is larger than a feed can be")
    except httpx2.RequestError as error:
        raise SourceUnavailable(f"the feed could not be read ({type(error).__name__})") from error
    return bytes(body)


def parse_feed(document: bytes) -> list[Upload]:
    """The uploads a feed lists. Entries without a valid video ID or publication time are left out.

    Raises:
        SourceUnavailable: the document is not a feed this parser will read.
    """
    parser = ElementTree.XMLParser(target=_NoDocumentType())
    try:
        parser.feed(document)
        root = parser.close()
    except _DocumentTypeDeclared:
        raise SourceUnavailable(
            "the feed declares a document type, which a feed never does"
        ) from None
    except ElementTree.ParseError:
        raise SourceUnavailable("the feed is not well-formed XML") from None
    if root.tag != f"{_ATOM}feed":
        raise SourceUnavailable("the document is not an Atom feed")

    uploads = []
    for entry in root.iter(f"{_ATOM}entry"):
        upload = _upload(entry)
        if upload is None:
            logger.warning("feed entry skipped: no video ID or publication time")
            continue
        uploads.append(upload)
    return uploads


class _DocumentTypeDeclared(Exception):
    pass


class _NoDocumentType(ElementTree.TreeBuilder):
    """Builds the tree, but stops the parser at a document type declaration, before its entities."""

    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise _DocumentTypeDeclared


def _upload(entry: ElementTree.Element) -> Upload | None:
    video_id = entry.findtext(f"{_YOUTUBE}videoId", "").strip()
    published_text = entry.findtext(f"{_ATOM}published", "").strip()
    if not is_video_id(video_id) or not published_text:
        return None
    try:
        published_at = datetime.fromisoformat(published_text)
    except ValueError:
        return None
    if published_at.tzinfo is None:
        return None  # a time without its zone is not an exact moment

    link = entry.find(f"{_ATOM}link[@rel='alternate']")
    href = link.get("href", "") if link is not None else ""
    title = entry.findtext(f"{_ATOM}title", "").strip()
    return Upload(
        youtube_video_id=video_id,
        title=title or None,
        publication=Publication.exact(published_at),
        is_short=href.startswith(_SHORTS_PREFIX),
    )
