"""Combine what the models returned for each chunk into one transcript (spec §19.2 step 7, §19.7).

The recogniser runs with no language, so it detects one per chunk; a mixed video
can have English chunks and Mandarin chunks. Not yet run on real audio (OD-17;
validated in M3 slice 7).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from n2watch.transcription.chunking import AudioChunk
from n2watch.transcription.joining import join_texts
from n2watch.transcription.reconciliation import TimedToken, is_spoken
from n2watch.transcription.segments import DEFAULT_MAX_SEGMENT_MS, Segment, build_segments

# The recogniser's names for the two languages N2Watch supports, and the codes
# stored for a video. Dongle saw only "Chinese", which it forced; what the model
# reports for English or for mixed speech is not yet seen (M3 slice 4).
LANGUAGE_CODES = {"English": "en", "Chinese": "zh"}


@dataclass(frozen=True)
class ChunkTranscript:
    """What the recogniser and the aligner returned for one chunk.

    The tokens are already on the recording's timeline (`AudioChunk.timestamp_ms`).
    A silent chunk has empty text and no tokens.
    """

    chunk: AudioChunk
    text: str
    language: str | None  # as the recogniser names it ("English"); None if it reported none
    tokens: tuple[TimedToken, ...]


def segments_from_chunks(
    chunk_transcripts: Sequence[ChunkTranscript],
    *,
    max_segment_ms: int = DEFAULT_MAX_SEGMENT_MS,
) -> list[Segment]:
    """Join the chunks' texts and tokens in order and build the video's segments from them.

    Raises:
        AlignmentError: as `build_segments`.
    """
    text = join_texts(result.text for result in chunk_transcripts)
    tokens = [token for result in chunk_transcripts for token in result.tokens]
    return build_segments(text, tokens, max_segment_ms=max_segment_ms)


def video_language(chunk_transcripts: Sequence[ChunkTranscript]) -> str | None:
    """The code of the language heard over the most audio, or None if it is not English or Mandarin.

    Only chunks with speech count; on a tie the language heard first wins. A
    language N2Watch does not support counts as unknown, so that a Japanese
    video with a minute of English is not called English.
    """
    speech_ms_by_language: dict[str | None, int] = {}
    for result in chunk_transcripts:
        if not any(is_spoken(char) for char in result.text):
            continue
        code = LANGUAGE_CODES.get(result.language or "")
        duration_ms = result.chunk.end_ms - result.chunk.start_ms
        speech_ms_by_language[code] = speech_ms_by_language.get(code, 0) + duration_ms

    if not speech_ms_by_language:
        return None
    # max keeps the first of equal values, and a dict keeps the order languages were heard in.
    return max(speech_ms_by_language, key=lambda code: speech_ms_by_language[code])
