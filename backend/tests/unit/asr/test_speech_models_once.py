"""C1 (WI-014): the speech models are loaded once per process, and used by one transcription at a time."""

import threading
import time

import pytest

from n2watch.asr.speech_models import SpeechModelsOnce, TranscriptionStopped
from tests.unit.asr.fakes import ALIGNER_MODEL, ASR_MODEL, FakeSpeechModels


def test_c1_threads_asking_at_once_load_the_models_once() -> None:
    loads = 0

    def slow_load() -> FakeSpeechModels:
        nonlocal loads
        loads += 1
        time.sleep(0.05)
        return FakeSpeechModels([])

    once = SpeechModelsOnce(ASR_MODEL, ALIGNER_MODEL, slow_load)
    seen: list[object] = []

    def use() -> None:
        with once.exclusive() as models:
            seen.append(models)

    threads = [threading.Thread(target=use) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert loads == 1
    assert len(seen) == 4 and all(models is seen[0] for models in seen)


def test_c4_one_transcription_uses_the_models_at_a_time() -> None:
    once = SpeechModelsOnce(ASR_MODEL, ALIGNER_MODEL, lambda: FakeSpeechModels([]))
    inside = 0
    most_inside = 0
    counter_lock = threading.Lock()

    def use() -> None:
        nonlocal inside, most_inside
        with once.exclusive():
            with counter_lock:
                inside += 1
                most_inside = max(most_inside, inside)
            time.sleep(0.02)
            with counter_lock:
                inside -= 1

    threads = [threading.Thread(target=use) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert most_inside == 1


def test_c2_a_transcription_told_to_stop_does_not_load_the_models() -> None:
    once = SpeechModelsOnce(ASR_MODEL, ALIGNER_MODEL, lambda: pytest.fail("loaded the models"))

    with pytest.raises(TranscriptionStopped), once.exclusive(should_stop=lambda: True):
        pytest.fail("lent the models")


def test_c2_a_transcription_waiting_for_the_models_stops_when_told() -> None:
    once = SpeechModelsOnce(ASR_MODEL, ALIGNER_MODEL, lambda: FakeSpeechModels([]))
    stop = threading.Event()
    outcome: list[str] = []

    def wait_for_the_models() -> None:
        try:
            with once.exclusive(should_stop=stop.is_set):
                outcome.append("lent")
        except TranscriptionStopped:
            outcome.append("stopped")

    with once.exclusive():
        waiting = threading.Thread(target=wait_for_the_models)
        waiting.start()
        stop.set()
        waiting.join(timeout=5)
        assert outcome == ["stopped"]  # while the models are still in use
