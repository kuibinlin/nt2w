"""Stand-ins for Qwen3-ASR and the forced aligner, and silent audio, for tests without models (spec §19.12)."""

import threading
from array import array
from dataclasses import dataclass, field

from n2watch.asr.speech_models import AlignedWord, Recognition, SpeechModelsOnce
from n2watch.transcription.chunking import SAMPLE_RATE
from n2watch.transcription.reconciliation import is_spoken

WORD_SECONDS = 0.5  # how long each fake word or character lasts
ASR_MODEL = "Qwen/Qwen3-ASR-0.6B@" + "a" * 40
ALIGNER_MODEL = "Qwen/Qwen3-ForcedAligner-0.6B@" + "b" * 40


def silence(seconds: float) -> array[float]:
    return array("f", bytes(4 * round(seconds * SAMPLE_RATE)))


def spoken_units(text: str) -> list[str]:
    """What the aligner times: runs of ASCII letters and digits (English words), single Han characters."""
    units: list[str] = []
    for char in text:
        if not is_spoken(char):
            units.append("")
        elif char.isascii() and units and units[-1] and units[-1][-1].isascii():
            units[-1] += char
        else:
            units.append(char)
    return [unit for unit in units if unit]


def words_back_to_back(text: str, start_seconds: float = 0.0) -> list[AlignedWord]:
    """The text's spoken units, timed one after another from start_seconds into the chunk."""
    return [
        AlignedWord(unit, start_seconds + i * WORD_SECONDS, start_seconds + (i + 1) * WORD_SECONDS)
        for i, unit in enumerate(spoken_units(text))
    ]


def said(text: str, language: str | None = "English", *, truncated: bool = False) -> Recognition:
    return Recognition(text, language, truncated)


@dataclass
class FakeSpeechModels:
    """Says the next scripted recognition for each chunk, and times its words back to back.

    `timings` replaces the timing of a given text; `align_error` is raised by
    every alignment. When `hold` is given, each recognition first waits for it,
    standing in for inference that takes a long time.
    """

    recognitions: list[Recognition]
    timings: dict[str, list[AlignedWord]] = field(default_factory=dict)
    align_error: Exception | None = None
    hold: threading.Event | None = None
    recognising: threading.Event = field(default_factory=threading.Event)
    recognised_seconds: list[float] = field(default_factory=list)
    aligned: list[tuple[str, str]] = field(default_factory=list)

    def recognise(self, samples: array[float]) -> Recognition:
        self.recognising.set()
        if self.hold is not None:
            self.hold.wait()
        self.recognised_seconds.append(len(samples) / SAMPLE_RATE)
        return self.recognitions[len(self.recognised_seconds) - 1]

    def align(self, samples: array[float], text: str, language: str) -> list[AlignedWord]:
        self.aligned.append((text, language))
        if self.align_error is not None:
            raise self.align_error
        return self.timings.get(text, words_back_to_back(text))


@dataclass
class CountingLoader:
    """Hands out the fake models and counts how often they were loaded."""

    models: FakeSpeechModels
    loads: int = 0

    def __call__(self) -> FakeSpeechModels:
        self.loads += 1
        return self.models


def models_once(models: FakeSpeechModels) -> tuple[SpeechModelsOnce, CountingLoader]:
    loader = CountingLoader(models)
    return SpeechModelsOnce(ASR_MODEL, ALIGNER_MODEL, loader), loader
