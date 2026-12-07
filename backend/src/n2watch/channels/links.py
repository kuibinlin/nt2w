"""What a user pasted to follow a channel, checked and turned into a channel ID or a page to look up.

Accepted (FR-03): a channel ID (`UC` and 22 more characters), a handle
(`@name`), and links on youtube.com, www.youtube.com or m.youtube.com to
`/channel/<ID>`, `/@<handle>`, `/c/<name>` or `/user/<name>`. A channel ID is
the answer itself. A handle or a name needs YouTube to find the ID, so it
becomes a page address built here from the checked handle or name: the text
the user pasted never travels further (spec sections 19.2 and 19.8).

Pure logic: no web, database or YouTube.
"""

import re
from dataclasses import dataclass
from urllib.parse import quote, unquote, urlsplit

CHANNEL_ID_PATTERN = re.compile(r"UC[0-9A-Za-z_-]{22}")
# YouTube's handles: 3 to 30 letters (of any script), digits, underscores,
# hyphens and dots. Legacy custom and user names (/c/, /user/) are the same
# characters, of any length up to 100.
HANDLE_PATTERN = re.compile(r"[\w.-]{3,30}")
LEGACY_NAME_PATTERN = re.compile(r"[\w.-]{1,100}")
YOUTUBE_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com"})
VIDEO_HOSTS = frozenset({"youtu.be", "www.youtu.be"})
VIDEO_PATHS = frozenset({"watch", "shorts", "live", "embed", "playlist"})
# Far longer than any channel link, short enough that nobody pastes a page of text.
MAX_LINK_LENGTH = 300

PAGE_ADDRESS = "https://www.youtube.com"

_MALFORMED_ID = (
    "That channel ID is not in YouTube's format: UC followed by 22 letters, digits, "
    "dashes or underscores."
)
_VIDEO_LINK = "That is a link to a video or a playlist. Paste the link to its channel instead."


class InvalidChannelLink(ValueError):
    """The text is not a form of channel link that N2Watch follows.

    The message says why, for the person who pasted it, and never repeats the text.
    """


@dataclass(frozen=True)
class ChannelPage:
    """A YouTube page that names a channel without giving its ID, built from a checked handle or name."""

    url: str


def parse_channel_link(text: str) -> str | ChannelPage:
    """Return the channel ID the text gives, or the YouTube page on which to look it up.

    Raises:
        InvalidChannelLink: the text is not a channel ID, a handle or a channel link on youtube.com.
    """
    text = text.strip()
    if len(text) > MAX_LINK_LENGTH:
        raise InvalidChannelLink("That is too long to be a channel link.")
    if CHANNEL_ID_PATTERN.fullmatch(text):
        return text
    if text.startswith("@"):
        return _handle_page(text.removeprefix("@"))
    if "/" not in text and "." not in text:
        if text.startswith("UC"):
            raise InvalidChannelLink(_MALFORMED_ID)
        raise InvalidChannelLink(
            "Paste a channel link, a handle such as @name, or a channel ID starting with UC."
        )
    return _parse_url(text)


def channel_url(youtube_channel_id: str) -> str:
    """The channel's page on YouTube, from its ID."""
    return f"{PAGE_ADDRESS}/channel/{youtube_channel_id}"


def is_channel_id(text: str) -> bool:
    return CHANNEL_ID_PATTERN.fullmatch(text) is not None


def _parse_url(text: str) -> str | ChannelPage:
    if "://" not in text:
        text = f"https://{text}"
    parts = urlsplit(text)
    host = (parts.hostname or "").lower()
    if host in VIDEO_HOSTS:
        raise InvalidChannelLink(_VIDEO_LINK)
    # The address part must be the host alone: no port, and no user name or
    # password, which could make a reader see one host while another is meant.
    is_plain_youtube_address = (
        parts.scheme in {"http", "https"} and host in YOUTUBE_HOSTS and parts.netloc.lower() == host
    )
    if not is_plain_youtube_address:
        raise InvalidChannelLink("Only channel links on youtube.com can be followed.")

    segments = [unquote(segment) for segment in parts.path.split("/") if segment]
    match segments:
        case ["channel", channel_id, *_]:
            if not CHANNEL_ID_PATTERN.fullmatch(channel_id):
                raise InvalidChannelLink(_MALFORMED_ID)
            return channel_id
        case [first, *_] if first.startswith("@"):
            return _handle_page(first.removeprefix("@"))
        case [("c" | "user") as kind, name, *_] if LEGACY_NAME_PATTERN.fullmatch(name):
            return ChannelPage(f"{PAGE_ADDRESS}/{kind}/{quote(name)}")
        case [first, *_] if first in VIDEO_PATHS:
            raise InvalidChannelLink(_VIDEO_LINK)
        case _:
            raise InvalidChannelLink(
                "That is not a link to a YouTube channel. Use a link such as youtube.com/@name."
            )


def _handle_page(handle: str) -> ChannelPage:
    if not HANDLE_PATTERN.fullmatch(handle):
        raise InvalidChannelLink(
            "That handle is not in YouTube's format: @ followed by 3 to 30 letters, digits, "
            "dots, dashes or underscores."
        )
    return ChannelPage(f"{PAGE_ADDRESS}/@{quote(handle)}")
