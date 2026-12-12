"""WI-007 C2 and C4: combining what the models returned for each chunk into one transcript (spec §19.2 step 7, §19.7)."""

import pytest

from nt2w.transcription.chunk_transcripts import (
    ChunkTranscript,
    segments_from_chunks,
    video_language,
)
from nt2w.transcription.chunking import SAMPLE_RATE, AudioChunk
from nt2w.transcription.reconciliation import TimedToken

TOKEN_MS = 1_000  # length of each token in the test data


def spoken(
    start_ms: int, end_ms: int, text: str, units: list[str], language: str | None
) -> ChunkTranscript:
    """A chunk from start_ms to end_ms whose units are timed back to back from its start."""
    tokens = tuple(
        TimedToken(unit, start_ms + i * TOKEN_MS, start_ms + (i + 1) * TOKEN_MS)
        for i, unit in enumerate(units)
    )
    return ChunkTranscript(chunk_at(start_ms, end_ms), text, language, tokens)


def silent(start_ms: int, end_ms: int, language: str | None = None) -> ChunkTranscript:
    return ChunkTranscript(chunk_at(start_ms, end_ms), "", language, ())


def chunk_at(start_ms: int, end_ms: int) -> AudioChunk:
    return AudioChunk(start_ms * SAMPLE_RATE // 1000, end_ms * SAMPLE_RATE // 1000)


# --- Joining chunks (AC-27) --------------------------------------------------------


def test_ac27_a_boundary_between_english_words_keeps_them_apart() -> None:
    """AC-27: `good` ends one chunk and `day.` starts the next; the segment reads `good day.`.

    Chunks here are short, so that a sentence across the boundary stays under the maximum length.
    """
    chunks = [
        spoken(0, 4_000, "It was a good", ["It", "was", "a", "good"], "English"),
        spoken(4_000, 9_000, "day. Then we left.", ["day", "Then", "we", "left"], "English"),
    ]

    segments = segments_from_chunks(chunks)

    assert [segment.text for segment in segments] == ["It was a good day.", "Then we left."]
    assert (segments[0].start_ms, segments[0].end_ms) == (0, 5_000)
    assert (segments[1].start_ms, segments[1].end_ms) == (5_000, 8_000)


def test_ac27_a_boundary_between_han_characters_adds_no_space() -> None:
    """AC-27: a cut between 去 and 公 leaves one segment, written without a space."""
    chunks = [
        spoken(0, 5_000, "我们今天去", list("我们今天去"), "Chinese"),
        spoken(5_000, 9_000, "公园。", list("公园"), "Chinese"),
    ]

    (segment,) = segments_from_chunks(chunks)

    assert segment.text == "我们今天去公园。"
    assert (segment.start_ms, segment.end_ms) == (0, 7_000)


def test_ac27_an_english_full_stop_at_a_boundary_before_mandarin_ends_its_segment() -> None:
    """AC-27 and AC-28: joining leaves the full stop followed by whitespace, so it ends the segment."""
    chunks = [
        spoken(0, 60_000, "It was good.", ["It", "was", "good"], "English"),
        spoken(60_000, 90_000, "我们走了。", list("我们走了"), "Chinese"),
    ]

    assert [segment.text for segment in segments_from_chunks(chunks)] == [
        "It was good.",
        "我们走了。",
    ]


def test_a_silent_chunk_between_two_spoken_ones_adds_nothing() -> None:
    chunks = [
        spoken(0, 60_000, "First part.", ["First", "part"], "English"),
        silent(60_000, 120_000, "English"),
        spoken(120_000, 150_000, "Second part.", ["Second", "part"], "English"),
    ]

    assert [segment.text for segment in segments_from_chunks(chunks)] == [
        "First part.",
        "Second part.",
    ]


def test_c2_no_written_character_is_lost_across_chunks() -> None:
    """C2: joined, the segments hold every non-space character of every chunk, in order."""
    chunks = [
        spoken(0, 3_000, "我用iPhone", ["我", "用", "iPhone"], "Chinese"),
        spoken(3_000, 6_000, "拍的。“好", ["拍", "的", "好"], "Chinese"),
        spoken(6_000, 9_000, "”It works.", ["It", "works"], "English"),
    ]

    segments = segments_from_chunks(chunks)

    assert "".join(segment.text for segment in segments).replace(" ", "") == (
        "我用iPhone拍的。“好”Itworks."
    )


# --- The video's language (C4) -----------------------------------------------------


def test_c4_the_language_covering_the_most_audio_wins() -> None:
    """C4: Dongle took the first chunk's language, which is not enough for mixed videos."""
    chunks = [
        spoken(0, 60_000, "Hello there.", ["Hello", "there"], "English"),
        spoken(60_000, 120_000, "你好。", list("你好"), "Chinese"),
        spoken(120_000, 150_000, "再见。", list("再见"), "Chinese"),
    ]

    assert video_language(chunks) == "zh"


def test_c4_english_is_stored_as_its_code() -> None:
    assert video_language([spoken(0, 30_000, "Hello.", ["Hello"], "English")]) == "en"


def test_c4_silent_chunks_do_not_count() -> None:
    """C4: two minutes of music the model calls Chinese do not make an English video Chinese."""
    chunks = [
        silent(0, 60_000, "Chinese"),
        silent(60_000, 120_000, "Chinese"),
        spoken(120_000, 150_000, "Hello.", ["Hello"], "English"),
    ]

    assert video_language(chunks) == "en"


def test_c4_a_language_nt2w_does_not_support_is_unknown_not_guessed() -> None:
    """C4: a Japanese video with a minute of English is not an English video."""
    chunks = [
        spoken(0, 60_000, "Hello.", ["Hello"], "English"),
        spoken(60_000, 120_000, "こんにちは。", ["こんにちは"], "Japanese"),
        spoken(120_000, 180_000, "さようなら。", ["さようなら"], "Japanese"),
    ]

    assert video_language(chunks) is None


def test_c4_languages_are_compared_one_by_one_not_pooled_as_unknown() -> None:
    """C4: 60 s of English outweighs 50 s of Japanese and 50 s of Korean, each on its own."""
    chunks = [
        spoken(0, 50_000, "こんにちは。", ["こんにちは"], "Japanese"),
        spoken(50_000, 100_000, "안녕하세요.", ["안녕하세요"], "Korean"),
        spoken(100_000, 160_000, "Hello.", ["Hello"], "English"),
    ]

    assert video_language(chunks) == "en"


@pytest.mark.parametrize(
    "chunks",
    [[], [silent(0, 60_000, "English")], [spoken(0, 30_000, "Hm.", ["Hm"], None)]],
    ids=["no-chunks", "only-silence", "no-language-reported"],
)
def test_c4_without_speech_in_a_known_language_the_language_is_unknown(
    chunks: list[ChunkTranscript],
) -> None:
    assert video_language(chunks) is None


def test_c4_on_a_tie_the_language_heard_first_wins() -> None:
    chunks = [
        spoken(0, 30_000, "你好。", list("你好"), "Chinese"),
        spoken(30_000, 60_000, "Hello.", ["Hello"], "English"),
    ]

    assert video_language(chunks) == "zh"
