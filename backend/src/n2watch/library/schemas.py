"""Response bodies of the feed and video routes.

Videos and channels are named by their YouTube IDs (ADR-0002). Titles,
summaries and transcripts are untrusted text, returned as JSON strings for the
page to show as text, never as markup.
"""

from datetime import date, datetime

from pydantic import BaseModel

from n2watch.channels.links import channel_url
from n2watch.channels.schemas import ChannelResponse
from n2watch.library.service import (
    LibraryVideo,
    ProcessingState,
    TimedSegment,
    VideoTranscript,
)
from n2watch.videos.playback import playback_url
from n2watch.videos.tables import PublicationPrecision


class SummaryResponse(BaseModel):
    text: str
    """Machine-written; plain text."""
    language: str
    """`en` or `zh`."""


class VideoResponse(BaseModel):
    youtube_video_id: str
    title: str | None
    youtube_url: str
    channel: ChannelResponse
    published_at: datetime | None
    """Null when YouTube gave only the date."""
    publication_date: date
    publication_precision: PublicationPrecision
    duration_seconds: int | None
    language: str | None
    """The transcript's language, `en` or `zh`; null until it is known."""
    processing_state: ProcessingState
    summary: SummaryResponse | None
    """The newest summary; null until one is written."""

    @classmethod
    def of(cls, video: LibraryVideo) -> VideoResponse:
        return cls(
            youtube_video_id=video.youtube_video_id,
            title=video.title,
            youtube_url=video.youtube_url,
            channel=ChannelResponse(
                youtube_channel_id=video.youtube_channel_id,
                name=video.channel_name,
                youtube_url=channel_url(video.youtube_channel_id),
            ),
            published_at=video.published_at,
            publication_date=video.publication_date,
            publication_precision=video.publication_precision,
            duration_seconds=video.duration_seconds,
            language=video.language,
            processing_state=video.processing_state,
            summary=None
            if video.summary is None
            else SummaryResponse(text=video.summary.text, language=video.summary.language),
        )


class VideoDetails(VideoResponse):
    transcript_truncated: bool
    """The recogniser stopped at its limit somewhere, so the transcript may miss speech (FR-09)."""

    @classmethod
    def of(cls, video: LibraryVideo) -> VideoDetails:
        return cls(
            **VideoResponse.of(video).model_dump(), transcript_truncated=video.transcript_truncated
        )


class VideoList(BaseModel):
    items: list[VideoResponse]
    next_cursor: str | None
    """Pass it as `cursor` for the next page; null on the last page."""


class SegmentResponse(BaseModel):
    index: int
    start_ms: int
    end_ms: int
    text: str
    playback_url: str
    """YouTube, from the user's lead-in before this segment's start (FR-14)."""

    @classmethod
    def of(
        cls, youtube_video_id: str, segment: TimedSegment, lead_in_seconds: int
    ) -> SegmentResponse:
        return cls(
            index=segment.index,
            start_ms=segment.start_ms,
            end_ms=segment.end_ms,
            text=segment.text,
            playback_url=playback_url(youtube_video_id, segment.start_ms, lead_in_seconds),
        )


class TranscriptResponse(BaseModel):
    youtube_video_id: str
    language: str | None
    truncated: bool
    paragraphs: list[str]
    """The readable full text, in paragraphs; empty until the transcript is complete."""
    segments: list[SegmentResponse]
    """In order; empty until the transcript is complete."""

    @classmethod
    def of(cls, transcript: VideoTranscript, lead_in_seconds: int) -> TranscriptResponse:
        return cls(
            youtube_video_id=transcript.youtube_video_id,
            language=transcript.language,
            truncated=transcript.truncated,
            paragraphs=list(transcript.paragraphs),
            segments=[
                SegmentResponse.of(transcript.youtube_video_id, segment, lead_in_seconds)
                for segment in transcript.segments
            ],
        )
