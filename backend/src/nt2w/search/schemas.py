"""The response of the search route (spec §11's example, with ADR-0002's cursor).

Text that came from outside (titles, transcripts, summaries) is sent as runs
of plain text, each marked highlighted or not, so that the page shows it as
text nodes and `<mark>`, never as HTML (FR-13).
"""

from datetime import date, datetime

from pydantic import BaseModel

from nt2w.search.matching import TextRun, TranscriptPlace
from nt2w.search.service import VideoResult
from nt2w.videos.playback import playback_url
from nt2w.videos.tables import PublicationPrecision


class Run(BaseModel):
    text: str
    highlighted: bool


def _runs(runs: tuple[TextRun, ...]) -> list[Run]:
    return [Run(text=run.text, highlighted=run.highlighted) for run in runs]


class Place(BaseModel):
    """Where the search was said: one segment, or a few in a row when it ran across them."""

    segment_index: int
    start_ms: int
    end_ms: int
    playback_url: str
    """The YouTube link, starting the user's lead-in before `start_ms` (FR-14)."""
    text: list[Run]


class SearchChannel(BaseModel):
    youtube_channel_id: str
    name: str | None


class SearchVideo(BaseModel):
    youtube_video_id: str
    youtube_url: str
    title: list[Run] | None
    title_matches: bool
    channel: SearchChannel
    published_at: datetime | None
    """The moment of publication, when YouTube gave it; otherwise only `publication_date` is known."""
    publication_date: date
    publication_precision: PublicationPrecision
    language: str | None
    """Of the transcript: `en`, `zh`, or null when unknown."""
    transcript_ready: bool
    """False while the video waits for its transcript: only its title and summary were searched."""
    occurrence_count: int
    """How many times the transcript says the search; `places` shows the first of them."""
    places: list[Place]
    more_places: bool
    """The transcript has places after the last of `places`; the Video details page shows them all."""
    summary_excerpt: list[Run] | None
    """Around the search in a summary that holds it; null if none does (OD-20)."""
    summary_language: str | None

    @classmethod
    def of(cls, video: VideoResult, lead_in_seconds: int) -> SearchVideo:
        return cls(
            youtube_video_id=video.youtube_video_id,
            youtube_url=video.youtube_url,
            title=_runs(video.title) if video.title is not None else None,
            title_matches=video.title_matches,
            channel=SearchChannel(
                youtube_channel_id=video.youtube_channel_id, name=video.channel_name
            ),
            published_at=video.published_at,
            publication_date=video.publication_date,
            publication_precision=video.publication_precision,
            language=video.language,
            transcript_ready=video.transcript_ready,
            occurrence_count=video.transcript.occurrence_count,
            places=[
                _place(video.youtube_video_id, place, lead_in_seconds)
                for place in video.transcript.places
            ],
            more_places=video.transcript.more_places,
            summary_excerpt=(
                _runs(video.summary_excerpt) if video.summary_excerpt is not None else None
            ),
            summary_language=video.summary_language,
        )


def _place(youtube_video_id: str, place: TranscriptPlace, lead_in_seconds: int) -> Place:
    return Place(
        segment_index=place.segment_index,
        start_ms=place.start_ms,
        end_ms=place.end_ms,
        playback_url=playback_url(youtube_video_id, place.start_ms, lead_in_seconds),
        text=_runs(place.runs),
    )


class SearchResults(BaseModel):
    query: str
    """The search as it was run: trimmed."""
    videos: list[SearchVideo]
    next_cursor: str | None
    """Pass it as `cursor` for the next page; null on the last page."""
