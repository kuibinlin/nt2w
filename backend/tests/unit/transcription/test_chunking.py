"""Splitting audio into chunks at quiet points, and placing model timestamps on the audio's timeline.

Ported from Dongle's tests/unit/pipeline/test_transcriber_audio.py and the
offset tests of test_qwen_torch.py, with times in integer milliseconds.
"""

import random
from array import array

import pytest

from n2watch.transcription.chunking import SAMPLE_RATE, AudioChunk, split_at_quiet_points

type Samples = array[float]


def noise(seconds: float, loudness: float = 0.5) -> Samples:
    generator = random.Random(1)
    count = round(seconds * SAMPLE_RATE)
    return array("f", (generator.uniform(-1, 1) * loudness for _ in range(count)))


def quiet(samples: Samples, start_seconds: float, end_seconds: float) -> None:
    for index in range(round(start_seconds * SAMPLE_RATE), round(end_seconds * SAMPLE_RATE)):
        samples[index] *= 0.01


# --- Splitting -----------------------------------------------------------------


def test_short_audio_is_one_chunk() -> None:
    chunks = split_at_quiet_points(noise(30), max_chunk_ms=60_000)

    assert chunks == [AudioChunk(start_sample=0, end_sample=30 * SAMPLE_RATE)]
    assert (chunks[0].start_ms, chunks[0].end_ms) == (0, 30_000)


def test_ac26_chunks_are_no_longer_than_the_limit_and_cover_the_audio_exactly() -> None:
    """AC-26: no chunk is longer than the limit; no gaps, no overlaps, in samples and in milliseconds."""
    samples = noise(100)

    chunks = split_at_quiet_points(samples, max_chunk_ms=30_000)

    assert len(chunks) > 3
    assert all(chunk.end_ms - chunk.start_ms <= 30_000 for chunk in chunks)
    assert all(chunk.end_sample - chunk.start_sample <= 30 * SAMPLE_RATE for chunk in chunks)
    assert chunks[0].start_sample == 0
    assert chunks[-1].end_sample == len(samples)
    for previous, chunk in zip(chunks, chunks[1:], strict=False):
        assert chunk.start_sample == previous.end_sample
        assert chunk.start_ms == previous.end_ms


def test_ac26_cuts_in_a_pause_before_the_limit() -> None:
    """AC-26: the cut falls in a half-second pause just before the limit."""
    samples = noise(50)
    quiet(samples, 27, 27.6)

    chunks = split_at_quiet_points(samples, max_chunk_ms=30_000)

    assert len(chunks) == 2
    assert 27_000 <= chunks[1].start_ms <= 27_600


def test_ac26_prefers_a_pause_between_sentences_to_a_gap_between_words() -> None:
    """AC-26: half a second of quiet wins over a shorter gap nearer the limit."""
    samples = noise(50)
    quiet(samples, 23, 23.6)  # a pause between sentences
    quiet(samples, 28, 28.15)  # a short gap between words, closer to the limit

    chunks = split_at_quiet_points(samples, max_chunk_ms=30_000)

    assert 23_000 <= chunks[1].start_ms <= 23_600


def test_ac26_a_pause_long_before_the_limit_is_not_used() -> None:
    """AC-26: only the last 10 seconds before the limit are searched, so chunks stay long."""
    samples = noise(50)
    quiet(samples, 16, 17)  # within half the limit, but more than 10 seconds before it

    chunks = split_at_quiet_points(samples, max_chunk_ms=30_000)

    assert 20_000 <= chunks[1].start_ms <= 30_000


def test_ac26_silence_is_cut_as_late_as_possible() -> None:
    """AC-26: of equally quiet windows the last wins."""
    silence = array("f", bytes(4 * 50 * SAMPLE_RATE))

    chunks = split_at_quiet_points(silence, max_chunk_ms=30_000)

    assert len(chunks) == 2
    assert 29_500 <= chunks[0].end_ms <= 30_000


def test_ac26_a_short_limit_keeps_chunks_at_least_half_the_limit() -> None:
    """AC-26: the search window is capped at half the limit, so only the last chunk is shorter."""
    samples = noise(10)
    quiet(samples, 0.5, 1.0)  # quiet, but too early to be used

    chunks = split_at_quiet_points(samples, max_chunk_ms=4_000)

    assert all(2_000 <= chunk.end_ms - chunk.start_ms <= 4_000 for chunk in chunks[:-1])
    assert chunks[-1].end_sample == len(samples)


def test_empty_audio_is_one_empty_chunk() -> None:
    assert split_at_quiet_points(array("f"), max_chunk_ms=60_000) == [AudioChunk(0, 0)]


def test_a_limit_shorter_than_two_samples_is_refused() -> None:
    with pytest.raises(ValueError, match="too short"):
        split_at_quiet_points(noise(1), max_chunk_ms=0)


# --- Placing model timestamps --------------------------------------------------


def test_ac26_a_timestamp_is_shifted_by_the_chunks_start() -> None:
    """AC-26: seconds from the chunk's start become milliseconds from the audio's start."""
    chunk = AudioChunk(start_sample=40 * SAMPLE_RATE, end_sample=100 * SAMPLE_RATE)

    assert chunk.timestamp_ms(1.234) == 41_234
    assert chunk.timestamp_ms(0.0) == 40_000


@pytest.mark.parametrize(
    ("seconds", "expected_ms"),
    [(-0.5, 40_000), (60.0, 100_000), (60.4, 100_000), (1e9, 100_000)],
    ids=["before-the-chunk", "at-its-end", "just-after-it", "far-after-it"],
)
def test_ac26_a_timestamp_outside_its_chunk_is_kept_inside_it(
    seconds: float, expected_ms: int
) -> None:
    """AC-26: a model timestamp can never land in a neighbouring chunk."""
    chunk = AudioChunk(start_sample=40 * SAMPLE_RATE, end_sample=100 * SAMPLE_RATE)

    assert chunk.timestamp_ms(seconds) == expected_ms


def test_ac26_every_timestamp_lies_inside_its_chunk_after_rounding() -> None:
    """AC-26: chunks that do not start on a whole millisecond still hold their timestamps."""
    chunk = AudioChunk(start_sample=123_457, end_sample=123_457 + 7_999)

    for thousandths in range(-100, 700):
        assert chunk.start_ms <= chunk.timestamp_ms(thousandths / 1000) <= chunk.end_ms
