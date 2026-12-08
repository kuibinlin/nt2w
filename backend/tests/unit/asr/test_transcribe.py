"""The chunk loop: audio → recognised, aligned chunks → a timed transcript (WI-014; Dongle's transcriber tests)."""

from collections.abc import Callable

import pytest
from structlog.testing import capture_logs

from n2watch.asr.speech_models import AlignedWord, AlignmentFailed, TranscriptionStopped
from n2watch.asr.transcribe import transcribe_samples
from n2watch.transcription.chunking import split_at_quiet_points
from n2watch.videos.transcripts import Transcript
from tests.unit.asr.fakes import (
    ALIGNER_MODEL,
    ASR_MODEL,
    FakeSpeechModels,
    models_once,
    said,
    silence,
)

CHUNK_MS = 10_000
SEGMENT_MS = 30_000


def run(
    models: FakeSpeechModels, seconds: float, should_stop: Callable[[], bool] = lambda: False
) -> tuple[Transcript, int]:
    once, loader = models_once(models)
    transcript = transcribe_samples(
        silence(seconds),
        once,
        max_chunk_ms=CHUNK_MS,
        max_segment_ms=SEGMENT_MS,
        should_stop=should_stop,
    )
    return transcript, loader.loads


def test_ac10_each_chunk_is_recognised_once_and_its_times_are_on_the_videos_timeline() -> None:
    """AC-10: long audio is recognised chunk by chunk, once each, with times on the video's timeline."""
    models = FakeSpeechModels([said("One."), said("Two."), said("Three.")])

    once, _ = models_once(models)
    transcript = transcribe_samples(
        silence(25), once, max_chunk_ms=CHUNK_MS, max_segment_ms=SEGMENT_MS
    )

    chunks = split_at_quiet_points(silence(25), CHUNK_MS)
    assert len(chunks) == 3
    assert models.recognised_seconds == [
        (chunk.end_sample - chunk.start_sample) / 16_000 for chunk in chunks
    ]
    assert [segment.text for segment in transcript.segments] == ["One.", "Two.", "Three."]
    # Each chunk's first word starts at the chunk's own start, in whole milliseconds.
    assert [segment.start_ms for segment in transcript.segments] == [c.start_ms for c in chunks]
    assert [segment.end_ms for segment in transcript.segments] == [c.start_ms + 500 for c in chunks]


def test_ac10_a_time_past_the_end_of_its_chunk_is_kept_inside_the_chunk() -> None:
    """AC-10: a word timed past its chunk's end stays inside the chunk, so chunks never overlap."""
    late = [AlignedWord("Late", 9.0, 99.0)]
    models = FakeSpeechModels([said("Late."), said("")], timings={"Late.": late})

    transcript, _ = run(models, 15)

    first_chunk = split_at_quiet_points(silence(15), CHUNK_MS)[0]
    [segment] = transcript.segments
    assert segment.end_ms == first_chunk.end_ms


def test_chunk_texts_are_joined_with_the_english_and_mandarin_rule() -> None:
    models = FakeSpeechModels([said("We met in", "English"), said("Singapore.", "English")])

    transcript, _ = run(models, 15)

    assert [s.text for s in transcript.segments] == ["We met in Singapore."]


def test_the_videos_language_is_the_one_heard_longest_as_a_code() -> None:
    models = FakeSpeechModels([said("你好。", "Chinese"), said("你好。", "Chinese"), said("Hi.")])

    transcript, _ = run(models, 25)

    assert transcript.language == "zh"


def test_silent_chunks_are_recognised_but_not_aligned() -> None:
    models = FakeSpeechModels([said("Hello."), said("", None), said("。", "Chinese")])

    transcript, _ = run(models, 25)

    assert models.aligned == [("Hello.", "English")]
    assert [s.text for s in transcript.segments] == ["Hello."]


def test_the_model_names_and_revisions_are_recorded_with_the_transcript() -> None:
    transcript, _ = run(FakeSpeechModels([said("Hello.")]), 5)

    assert transcript.asr_model == ASR_MODEL
    assert transcript.aligner_model == ALIGNER_MODEL


# --- Truncation (AC-29) ------------------------------------------------------------


def test_ac29_a_chunk_stopped_at_the_token_limit_marks_the_transcript_truncated() -> None:
    models = FakeSpeechModels([said("One."), said("Two", truncated=True), said("Three.")])

    transcript, _ = run(models, 25)

    assert transcript.truncated


def test_ac29_a_transcript_with_no_truncated_chunk_is_not_marked() -> None:
    transcript, _ = run(FakeSpeechModels([said("One."), said("Two.")]), 15)

    assert not transcript.truncated


# --- Loading the models (C1) -------------------------------------------------------


def test_c1_models_load_on_first_use_and_are_kept_for_the_next_transcription() -> None:
    models = FakeSpeechModels([said("One."), said("Two.")])
    once, loader = models_once(models)

    for _ in range(2):
        transcribe_samples(silence(5), once, max_chunk_ms=CHUNK_MS, max_segment_ms=SEGMENT_MS)

    assert loader.loads == 1


def test_c1_empty_audio_gives_an_empty_transcript_without_loading_the_models() -> None:
    transcript, loads = run(FakeSpeechModels([]), 0)

    assert (transcript.segments, transcript.language, loads) == ((), None, 0)


# --- Alignment failure (AC-23, AC-30, ADR-0008) ---------------------------------------


def test_ac23_an_aligner_that_refuses_the_chunk_fails_the_transcription() -> None:
    models = FakeSpeechModels(
        [said("こんにちは。", "Japanese")], align_error=AlignmentFailed("Japanese is not supported")
    )

    with pytest.raises(AlignmentFailed):
        run(models, 5)


def test_ac23_speech_with_no_language_named_fails_rather_than_guessing_one() -> None:
    models = FakeSpeechModels([said("Hello.", None)])

    with pytest.raises(AlignmentFailed, match="no language"):
        run(models, 5)

    assert models.aligned == []


def test_ac23_speech_the_aligner_returns_no_timings_for_fails_the_transcription() -> None:
    models = FakeSpeechModels([said("Hello."), said("World.")], timings={"World.": []})

    with pytest.raises(AlignmentFailed, match="Chunk 1"):
        run(models, 15)


def test_ac30_timings_that_do_not_match_the_text_fail_without_quoting_it() -> None:
    wrong = [AlignedWord("Goodbye", 0.0, 0.5)]
    models = FakeSpeechModels([said("Hello secret.")], timings={"Hello secret.": wrong})

    with pytest.raises(AlignmentFailed) as raised:
        run(models, 5)

    assert "secret" not in str(raised.value) and "Hello" not in str(raised.value)


def test_ac23_an_error_that_is_not_about_alignment_is_left_as_it_is() -> None:
    models = FakeSpeechModels([said("Hello.")], align_error=MemoryError())

    with pytest.raises(MemoryError):
        run(models, 5)


# --- Stopping (C2) -----------------------------------------------------------------


def test_c2_a_transcription_asked_to_stop_makes_no_further_model_call() -> None:
    models = FakeSpeechModels([said("One."), said("Two."), said("Three.")])
    calls = 0

    def stop_after_first_chunk() -> bool:
        nonlocal calls
        calls += 1
        return len(models.aligned) == 1

    with pytest.raises(TranscriptionStopped):
        run(models, 25, stop_after_first_chunk)

    assert len(models.recognised_seconds) == 1


def test_each_chunk_is_logged_as_n_of_n_with_counts_and_never_what_was_said() -> None:
    """A long transcription can be followed in the log; the log carries no transcript text (§17.8)."""
    models = FakeSpeechModels([said("One."), said("Two."), said("Three.")])

    with capture_logs() as logs:
        run(models, 25)

    assert [entry["event"] for entry in logs] == [
        "audio split into chunks",
        "speech models ready",
        "chunk transcribed",
        "chunk transcribed",
        "chunk transcribed",
        "transcript built",
    ]
    assert (logs[0]["audio_seconds"], logs[0]["chunks"]) == (25, 3)
    assert [(entry["chunk"], entry["chunks"]) for entry in logs[2:5]] == [(1, 3), (2, 3), (3, 3)]
    assert all(isinstance(entry["seconds"], float) for entry in logs[1:5])
    assert (logs[5]["segments"], logs[5]["language"]) == (3, "en")
    logged_values = " ".join(str(value) for entry in logs for value in entry.values())
    assert not any(words in logged_values for words in ("One", "Two", "Three"))
