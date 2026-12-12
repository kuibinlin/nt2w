"""The notification message about one video: plain text, enough to decide, within the platform's limit.

On many days the chat message is all a user sees of NT2W (design brief,
task T9). Its first line says what the video is (title and channel) and its
second why it matters (the summary's overview); the key takeaways, how long
the video is, when it was published, and the links follow (FR-16, AC-32):

    The Future of AI in Singapore · AI Technology
    The speaker argues that Singapore has invested heavily in AI.

    Key takeaways
    - Investment is rising.

    16 min, published 7 Dec 2026, 10:30 (Singapore time). Summary written by a machine; it may contain errors.
    Watch on YouTube: https://www.youtube.com/watch?v=…
    Read the full summary in NT2W: https://…/videos/…

Without the instance's public address the last line has no link: "More in
NT2W: the full summary and the transcript." A video found by a channel's first
check or a check of past dates is not a new upload (ADR-0018), and its message
starts by saying so: "Earlier video, published 5 Dec 2026".

The title, the channel's name and the summary come from outside and are
untrusted: control and text-direction characters are removed, and an
invisible word joiner follows every `@`, every "://" and every dot of a domain,
so that no text can mention `@channel` or a person or add a link of its own.
The platform's notifier then escapes the whole text for its own markup
(`Notifier.escaped`), and asks the platform not to preview links.

One message per video and destination (ADR-0018): when it is too long for the
platform, takeaways are dropped from the end, then the overview is cut;
the lines naming the video and the footer always stay. Pure: no database,
web or queue.
"""

import re
from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from nt2w.discovery.windows import Publication
from nt2w.notifications.history import DeliveryKind
from nt2w.notifications.notifier import Notifier
from nt2w.notifications.summary_text import summary_parts
from nt2w.transcription.joining import join_texts

# Long enough for any YouTube title (100 characters) or channel name; text
# from outside is clipped so that the title line and the footer always fit.
MAX_TITLE_LENGTH = 200
MAX_CHANNEL_NAME_LENGTH = 100

WORD_JOINER = "\u2060"  # Invisible, and keeps the characters on each side apart.
ELLIPSIS = "…"

# C0 and C1 controls, and the marks and overrides that change the direction of
# text, which could make a title read differently from what it is. Newlines
# are handled apart.
_INVISIBLE = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")

# A dot between a letter or digit and a letter, as in "example.com" (not "3.5").
_DOMAIN_DOT = re.compile(r"(?<=[A-Za-z0-9])\.(?=[A-Za-z])")

# The kinds of delivery whose video is not a new upload.
_EARLIER_VIDEO = frozenset({DeliveryKind.INITIAL, DeliveryKind.HISTORICAL})

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass(frozen=True)
class VideoNotice:
    """What a message says about a video."""

    title: str | None
    channel_name: str | None
    publication: Publication
    summary_text: str
    youtube_url: str
    nt2w_url: str | None
    """The video's page in NT2W, when the instance's public address is set (AC-32)."""
    duration_seconds: int | None
    kind: DeliveryKind


def message_text(notice: VideoNotice, timezone: ZoneInfo, notifier: Notifier) -> str:
    """The message as `notifier`'s platform must receive it, within its limit.

    Times are written in `timezone`, the user's.
    """
    title = _clipped(_one_line(notice.title or "Untitled video"), MAX_TITLE_LENGTH)
    channel = _clipped(
        _one_line(notice.channel_name or "A YouTube channel"), MAX_CHANNEL_NAME_LENGTH
    )
    # The title first, as the Feed shows it; a middle dot, because titles have colons.
    title_line = f"{title} · {channel}"
    if notice.kind in _EARLIER_VIDEO:
        published_on = _date(_published_day(notice.publication, timezone))
        head = f"Earlier video, published {published_on}\n{title_line}"
    else:
        head = title_line
    published = _published(notice.publication, timezone)
    when = (
        f"Published {published}."
        if notice.duration_seconds is None
        else f"{_length(notice.duration_seconds)}, published {published}."
    )
    footer = [
        f"{when} Summary written by a machine; it may contain errors.",
        f"Watch on YouTube: {notice.youtube_url}",
        "More in NT2W: the full summary and the transcript."
        if notice.nt2w_url is None
        else f"Read the full summary in NT2W: {notice.nt2w_url}",
    ]

    parts = summary_parts(_untrusted(notice.summary_text))
    # Joined as transcript text is, so that Chinese gets no space between sentences.
    overview = join_texts(parts[0].lines) if parts else ""
    takeaways = parts[1] if len(parts) > 1 else None
    heading = takeaways.heading if takeaways is not None else None
    items = takeaways.lines if takeaways is not None else []

    def compose(overview: str, item_count: int) -> str:
        blocks = [f"{head}\n{overview}" if overview else head]
        if heading is not None and item_count > 0:
            shown = [f"- {item}" for item in items[:item_count]]
            if item_count < len(items):
                shown.append(f"- {ELLIPSIS}")
            blocks.append("\n".join([heading, *shown]))
        blocks.append("\n".join(footer))
        return notifier.escaped("\n\n".join(blocks))

    def fits(text: str) -> bool:
        return _utf16_length(text) <= notifier.max_message_length

    for item_count in range(len(items), 0, -1):
        text = compose(overview, item_count)
        if fits(text):
            return text
    text = compose(overview, 0)
    if fits(text):
        return text
    # The longest start of the overview that fits, found by halving.
    shortest, longest = 0, len(overview)
    while shortest < longest:
        middle = (shortest + longest + 1) // 2
        if fits(compose(overview[:middle].rstrip() + ELLIPSIS, 0)):
            shortest = middle
        else:
            longest = middle - 1
    return compose(overview[:shortest].rstrip() + ELLIPSIS, 0)


def _untrusted(text: str) -> str:
    """Text from outside with nothing invisible in it, no `@` that could mention anyone, and no link."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # The line and paragraph separators break a line as a newline does.
    text = text.replace("\u2028", "\n").replace("\u2029", "\n")
    text = _INVISIBLE.sub("", text)
    text = text.replace("@", "@" + WORD_JOINER)
    # Platforms turn "https://..." and bare domains into links, and a link in a
    # title or a summary could pass for one of ours.
    text = text.replace("://", ":" + WORD_JOINER + "//")
    return _DOMAIN_DOT.sub("." + WORD_JOINER, text)


def _one_line(text: str) -> str:
    return " ".join(_untrusted(text).split())


def _clipped(text: str, max_length: int) -> str:
    return text if len(text) <= max_length else text[: max_length - 1].rstrip() + ELLIPSIS


def _published(publication: Publication, timezone: ZoneInfo) -> str:
    """ "7 Dec 2026, 10:30 (Singapore time)"; a date alone when YouTube gave no time (ADR-0011)."""
    if publication.published_at is None:
        return _date(publication.publication_date)
    local = publication.published_at.astimezone(timezone)
    return f"{_date(local)}, {local:%H:%M} ({_zone_name(timezone)})"


def _published_day(publication: Publication, timezone: ZoneInfo) -> date:
    """The day the video was published, in `timezone` when YouTube gave a time."""
    if publication.published_at is None:
        return publication.publication_date
    return publication.published_at.astimezone(timezone).date()


def _length(seconds: int) -> str:
    """ "16 min", "1 hr 2 min", "2 hr", "Under 1 min": the Feed's words (`formatDuration`)."""
    minutes = (seconds + 30) // 60  # Half a minute rounds up, as JavaScript's Math.round does.
    if minutes == 0:
        return "Under 1 min"
    hours, minutes_past_the_hour = divmod(minutes, 60)
    if hours == 0:
        return f"{minutes} min"
    if minutes_past_the_hour == 0:
        return f"{hours} hr"
    return f"{hours} hr {minutes_past_the_hour} min"


def _date(day: date) -> str:
    """ "7 Dec 2026", in English whatever the server's locale."""
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


def _zone_name(timezone: ZoneInfo) -> str:
    """ "Singapore time" for Asia/Singapore, "New York time" for America/New_York; "UTC"."""
    if timezone.key == "UTC":
        return "UTC"
    place = timezone.key.rsplit("/", 1)[-1].replace("_", " ")
    return f"{place} time"


def _utf16_length(text: str) -> int:
    """The length as Telegram counts it, in UTF-16 code units: an emoji counts two."""
    return len(text.encode("utf-16-le")) // 2
