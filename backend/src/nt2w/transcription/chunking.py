"""Split a recording into chunks the speech models can take, cutting at quiet points.

The models accept a limited length of audio at once (60 seconds in practice, spec
§19.3), so a long recording is cut into chunks that cover it exactly, without gaps
or overlaps. Nothing is recognised twice, so there is no text at a boundary to
deduplicate. Each cut is made in a pause, so that a sentence is rarely split.

Samples are 16 kHz mono, in any sequence of floats (an array, a memoryview of
FFmpeg's output, a numpy array). A chunk is a pair of boundaries; the caller
slices its own audio.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import accumulate

SAMPLE_RATE = 16_000  # samples per second, mono: what Qwen3-ASR expects

# A cut is looked for in the last 10 seconds before a chunk would be too long.
QUIET_SEARCH_SAMPLES = 10 * SAMPLE_RATE

# Half a second of quiet is usually a pause between sentences or clauses. Shorter
# gaps fall between words, and cutting there would split a sentence in two.
PAUSE_SAMPLES = SAMPLE_RATE // 2


@dataclass(frozen=True)
class AudioChunk:
    """The samples from start_sample up to, not including, end_sample of a recording."""

    start_sample: int
    end_sample: int

    @property
    def start_ms(self) -> int:
        return _samples_to_ms(self.start_sample)

    @property
    def end_ms(self) -> int:
        return _samples_to_ms(self.end_sample)

    def timestamp_ms(self, seconds_in_chunk: float) -> int:
        """Place a model timestamp, given in seconds from this chunk's start, on the recording's timeline.

        This is where the models' seconds become integer milliseconds. The time is
        clamped to the chunk after rounding, so it can never land in a neighbouring
        chunk, whatever the model reports.
        """
        duration_ms = self.end_ms - self.start_ms
        offset_ms = min(max(round(seconds_in_chunk * 1000), 0), duration_ms)
        return self.start_ms + offset_ms


def split_at_quiet_points(samples: Sequence[float], max_chunk_ms: int) -> list[AudioChunk]:
    """Split audio into chunks of at most max_chunk_ms, each cut in the quietest pause before the limit.

    The search for a pause is capped at half the limit, so every chunk but the
    last is at least half the limit long.
    """
    max_length = max_chunk_ms * SAMPLE_RATE // 1000
    if max_length < 2:
        raise ValueError(f"A chunk limit of {max_chunk_ms} ms is too short to split audio")
    search_length = min(QUIET_SEARCH_SAMPLES, max_length // 2)

    chunks: list[AudioChunk] = []
    start = 0
    while len(samples) - start > max_length:
        search_start = start + max_length - search_length
        cut = search_start + _quietest_point(samples[search_start : start + max_length])
        chunks.append(AudioChunk(start, cut))
        start = cut
    chunks.append(AudioChunk(start, len(samples)))
    return chunks


def _quietest_point(stretch: Sequence[float]) -> int:
    """Index of the middle of the quietest pause in stretch (smallest sum of absolute sample values).

    Of equally quiet pauses the last one wins, which keeps chunks long.
    """
    if len(stretch) <= PAUSE_SAMPLES:
        return len(stretch) // 2
    loudness_so_far = list(accumulate((abs(sample) for sample in stretch), initial=0.0))
    pause_loudness = [
        loudness_so_far[start + PAUSE_SAMPLES] - loudness_so_far[start]
        for start in range(len(stretch) - PAUSE_SAMPLES + 1)
    ]
    quietest = min(pause_loudness)
    last_quietest_start = max(
        start for start, loudness in enumerate(pause_loudness) if loudness == quietest
    )
    return last_quietest_start + PAUSE_SAMPLES // 2


def _samples_to_ms(samples: int) -> int:
    # Rounded down, so that a chunk of at most max_chunk_ms worth of samples is
    # also at most max_chunk_ms long in milliseconds.
    return samples * 1000 // SAMPLE_RATE
