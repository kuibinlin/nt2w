"""Turn a recording into a timed transcript: decode, split, recognise and align each chunk, build segments.

The steps of spec §19.2, 4 to 7. The models are behind `SpeechModels`; the rest
is the pure pipeline of `n2watch.transcription`. Blocking: the stage runs it in
a thread, and asks it to stop through `should_stop`, which it checks before
each model call, since a model call itself cannot be interrupted.
"""

from collections.abc import Callable
from pathlib import Path

import structlog

from n2watch.asr.audio import decode_audio
from n2watch.asr.speech_models import (
    AlignmentFailed,
    Samples,
    SpeechModels,
    SpeechModelsOnce,
)
from n2watch.core.settings import JobSettings
from n2watch.transcription.chunk_transcripts import (
    ChunkTranscript,
    segments_from_chunks,
    video_language,
)
from n2watch.transcription.chunking import AudioChunk, split_at_quiet_points
from n2watch.transcription.reconciliation import AlignmentError, TimedToken, is_spoken
from n2watch.videos.transcripts import Transcript

logger = structlog.stdlib.get_logger(__name__)


class TranscriptionStopped(Exception):
    """The transcription was asked to stop: its job was taken away, or its worker is stopping."""


def transcribe(
    audio_path: Path,
    models: SpeechModelsOnce,
    settings: JobSettings,
    should_stop: Callable[[], bool],
) -> Transcript:
    """Transcribe an audio file, with the chunk and segment lengths of the settings.

    Raises:
        TranscriptionError: the audio could not be decoded.
        AlignmentFailed: a chunk's speech could not be timed; nothing is returned (ADR-0008).
        TranscriptionStopped: `should_stop` said so.
    """
    samples = decode_audio(
        audio_path, timeout_seconds=settings.transcription_decode_timeout_seconds
    )
    return transcribe_samples(
        samples,
        models,
        max_chunk_ms=settings.transcription_chunk_seconds * 1000,
        max_segment_ms=settings.transcription_max_segment_seconds * 1000,
        should_stop=should_stop,
    )


def transcribe_samples(
    samples: Samples,
    models: SpeechModelsOnce,
    *,
    max_chunk_ms: int,
    max_segment_ms: int,
    should_stop: Callable[[], bool] = lambda: False,
) -> Transcript:
    """Transcribe decoded audio chunk by chunk; raises as `transcribe` does."""
    chunk_transcripts: list[ChunkTranscript] = []
    truncated = False
    if samples:  # audio with no samples needs no model
        with models.exclusive() as speech:
            for index, chunk in enumerate(split_at_quiet_points(samples, max_chunk_ms)):
                chunk_samples = samples[chunk.start_sample : chunk.end_sample]
                chunk_transcript, chunk_truncated = _transcribe_chunk(
                    speech, index, chunk, chunk_samples, should_stop
                )
                chunk_transcripts.append(chunk_transcript)
                truncated = truncated or chunk_truncated

    try:
        segments = segments_from_chunks(chunk_transcripts, max_segment_ms=max_segment_ms)
    except AlignmentError as error:
        raise AlignmentFailed(str(error)) from error
    return Transcript(
        language=video_language(chunk_transcripts),
        segments=tuple(segments),
        truncated=truncated,
        asr_model=models.asr_model,
        aligner_model=models.aligner_model,
    )


def _transcribe_chunk(
    speech: SpeechModels,
    index: int,
    chunk: AudioChunk,
    samples: Samples,
    should_stop: Callable[[], bool],
) -> tuple[ChunkTranscript, bool]:
    """Recognise one chunk and, if it has speech, align it, with times in ms on the recording's timeline.

    Returns the chunk's transcript, and whether the recogniser stopped at its token limit in it.
    """
    _stop_if_asked(should_stop)
    heard = speech.recognise(samples)
    if heard.truncated:
        logger.warning("chunk stopped at the token limit; transcript marked truncated", chunk=index)
    if not any(is_spoken(char) for char in heard.text):
        # Silence or music: nothing to time (spec §19.4).
        return ChunkTranscript(chunk, "", heard.language, ()), heard.truncated
    if heard.language is None:
        raise AlignmentFailed(
            f"Chunk {index}: the recogniser named no language, so the aligner cannot be told one"
        )

    _stop_if_asked(should_stop)
    words = speech.align(samples, heard.text, heard.language)
    if not words:
        raise AlignmentFailed(
            f"Chunk {index}: speech was recognised but the aligner timed none of it"
        )
    tokens = tuple(
        TimedToken(
            word.text, chunk.timestamp_ms(word.start_seconds), chunk.timestamp_ms(word.end_seconds)
        )
        for word in words
    )
    return ChunkTranscript(chunk, heard.text, heard.language, tokens), heard.truncated


def _stop_if_asked(should_stop: Callable[[], bool]) -> None:
    if should_stop():
        raise TranscriptionStopped
