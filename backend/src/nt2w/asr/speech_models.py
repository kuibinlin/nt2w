"""The seam between the transcription stage and a speech backend (spec §12): recognise a chunk, then align it.

The transformers adapter (`transformers_models.py`, ADR-0001) is the backend in
use; the tests use a fake. Both take 16 kHz mono float32 samples, one chunk of
at most a minute or so, and report times in seconds from the chunk's start, as
the models do; the stage turns them into milliseconds on the video's timeline.
"""

import threading
from array import array
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Protocol

type Samples = array[float]
"""16 kHz mono audio as float32 samples (`array("f")`)."""

# How often a transcription waiting for the models looks whether it should stop.
STOP_CHECK_SECONDS = 1.0


class TranscriptionError(Exception):
    """The audio could not be transcribed. Trying again may help (a crash, a timeout)."""


class AlignmentFailed(TranscriptionError):
    """The aligner could not time the recognised text, so no timestamp can be trusted.

    Recognition and alignment give the same result every time for the same
    audio and models, so trying again fails the same way (ADR-0008). The
    message gives positions and language names, never transcript text.
    """


class TranscriptionStopped(Exception):
    """The transcription was asked to stop: its job was taken away, or its worker is stopping."""


@dataclass(frozen=True)
class Recognition:
    """What the recogniser heard in one chunk."""

    text: str  # punctuated, as written by the model; empty for silence or music
    language: str | None  # the model's name for it ("English", "Chinese"); None if it gave none
    truncated: bool  # the model stopped at its token limit, so the text may be cut short


@dataclass(frozen=True)
class AlignedWord:
    """One timed token from the aligner: a word in English, a character in Mandarin."""

    text: str
    start_seconds: float  # from the start of the chunk
    end_seconds: float


class SpeechModels(Protocol):
    def recognise(self, samples: Samples) -> Recognition:
        """Recognise the chunk's speech, detecting its language."""
        ...

    def align(self, samples: Samples, text: str, language: str) -> Sequence[AlignedWord]:
        """Time the spoken letters and digits of `text` in the chunk.

        Raises:
            AlignmentFailed: the aligner refuses this language or this text.
        """
        ...


class SpeechModelsOnce:
    """Speech models loaded when a transcription first needs them, then kept for the life of the process.

    Loading takes long and the models take gigabytes, so a process loads them
    once (spec §19.4) and lets one transcription use them at a time: two at once
    would need twice the memory and would not run faster on one device. The
    names, with their revisions, are known before loading, so a transcript of
    silent audio records them without loading anything.
    """

    def __init__(
        self, asr_model: str, aligner_model: str, load: Callable[[], SpeechModels]
    ) -> None:
        self.asr_model = asr_model
        self.aligner_model = aligner_model
        self._load = load
        self._models: SpeechModels | None = None
        self._in_use = threading.Lock()

    @contextmanager
    def exclusive(self, should_stop: Callable[[], bool] = lambda: False) -> Iterator[SpeechModels]:
        """Wait until no other transcription uses the models, then lend them, loading them the first time.

        Raises:
            TranscriptionStopped: `should_stop` said so while waiting, or before loading.
        """
        while not self._in_use.acquire(timeout=STOP_CHECK_SECONDS):
            if should_stop():
                raise TranscriptionStopped
        try:
            if should_stop():
                raise TranscriptionStopped
            if self._models is None:
                self._models = self._load()
            yield self._models
        finally:
            self._in_use.release()
