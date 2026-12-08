"""The transformers adapter's parts that need no model (WI-014 C7, C8, AC-29; Dongle's qwen_torch tests).

Recognition and alignment themselves need the weights and the asr/ environment;
they are checked on real audio in M3 slice 7.
"""

import subprocess
import sys
from array import array
from typing import Any

import pytest
from pydantic import SecretStr

from n2watch.asr import transformers_models
from n2watch.asr.speech_models import AlignmentFailed, TranscriptionError
from n2watch.asr.transformers_models import (
    choose_device,
    choose_dtype,
    max_new_tokens,
    stopped_at_token_limit,
    transformers_checkpoint,
    transformers_speech_models,
)
from n2watch.core.settings import JobSettings

REVISION = "0123456789abcdef0123456789abcdef01234567"


def settings(**changes: object) -> JobSettings:
    defaults = JobSettings(
        database_url=SecretStr("postgresql+psycopg://n2watch@postgres/n2watch"),
        redis_url=SecretStr("redis://redis:6379/0"),
    )
    return defaults.model_copy(update=changes)


@pytest.mark.parametrize(
    ("name", "checkpoint"),
    [
        ("Qwen/Qwen3-ASR-0.6B", "Qwen/Qwen3-ASR-0.6B-hf"),
        ("Qwen/Qwen3-ASR-1.7B", "Qwen/Qwen3-ASR-1.7B-hf"),
        ("Qwen/Qwen3-ForcedAligner-0.6B", "Qwen/Qwen3-ForcedAligner-0.6B-hf"),
    ],
)
def test_the_settings_names_map_to_the_transformers_checkpoints(name: str, checkpoint: str) -> None:
    assert transformers_checkpoint(name) == checkpoint


@pytest.mark.parametrize(
    ("requested", "gpus", "device"),
    [
        ("auto", ["cuda"], "cuda"),
        ("auto", [], "cpu"),
        # A Mac's GPU when there is no CUDA one (WI-023).
        ("auto", ["mps"], "mps"),
        ("auto", ["cuda", "mps"], "cuda"),
        ("cpu", ["cuda"], "cpu"),
        ("cuda", ["cuda"], "cuda"),
        ("mps", ["mps"], "mps"),
    ],
)
def test_choose_device(requested: str, gpus: list[str], device: str) -> None:
    assert choose_device(requested, gpus=gpus) == device


@pytest.mark.parametrize("requested", ["cuda", "mps"])
def test_asking_for_a_missing_gpu_raises_a_transcription_error(requested: str) -> None:
    with pytest.raises(TranscriptionError, match=f"N2WATCH_TRANSCRIPTION_DEVICE is {requested}"):
        choose_device(requested, gpus=[])


def test_bfloat16_on_cuda_float32_on_the_cpu_and_a_macs_gpu() -> None:
    assert [choose_dtype(device) for device in ("cuda", "cpu", "mps")] == [
        "bfloat16",
        "float32",
        "float32",
    ]


def test_the_token_budget_grows_with_the_audio() -> None:
    assert max_new_tokens(500) == 128
    assert max_new_tokens(60_000) == 60 * 12 + 32
    assert max_new_tokens(180_000) == 180 * 12 + 32


@pytest.mark.parametrize(
    ("generated", "truncated"),
    [
        ([5, 6, 7, 8], True),  # the budget of four tokens is used up, the last is not an end token
        ([5, 6, 7, 2], False),  # the budget is used up, but the model ended on its own
        ([5, 6, 2], False),  # stopped before the budget
    ],
)
def test_ac29_a_chunk_is_truncated_when_it_used_its_budget_without_ending(
    generated: list[int], truncated: bool
) -> None:
    assert stopped_at_token_limit(generated, limit=4, end_token_ids=[2, 3]) is truncated


def test_c7_the_models_are_not_loaded_without_pinned_revisions() -> None:
    with pytest.raises(TranscriptionError, match="N2WATCH_TRANSCRIPTION_MODEL_REVISION"):
        transformers_speech_models(settings(transcription_aligner_revision=REVISION))
    with pytest.raises(TranscriptionError, match="N2WATCH_TRANSCRIPTION_ALIGNER_REVISION"):
        transformers_speech_models(settings(transcription_model_revision=REVISION))


def test_c7_the_recorded_model_names_carry_their_revisions() -> None:
    once = transformers_speech_models(
        settings(
            transcription_model="Qwen/Qwen3-ASR-1.7B",
            transcription_model_revision=REVISION,
            transcription_aligner_revision=REVISION,
        )
    )

    assert once.asr_model == f"Qwen/Qwen3-ASR-1.7B@{REVISION}"
    assert once.aligner_model == f"Qwen/Qwen3-ForcedAligner-0.6B@{REVISION}"


def test_c8_without_pytorch_loading_raises_a_transcription_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "torch", None)

    with pytest.raises(TranscriptionError, match="asr/ environment"):
        transformers_models.TransformersSpeechModels(
            model="Qwen/Qwen3-ASR-0.6B",
            model_revision=REVISION,
            aligner_revision=REVISION,
            device="auto",
        )


def test_c8_the_worker_process_imports_no_model_library() -> None:
    program = (
        "import sys\n"
        "import n2watch.worker_main\n"
        "print(','.join(n for n in ('torch', 'transformers', 'numpy') if n in sys.modules))\n"
    )

    result = subprocess.run(
        [sys.executable, "-c", program], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == ""


class _RefusingAlignerProcessor:
    def prepare_forced_aligner_inputs(self, **arguments: Any) -> Any:
        raise ValueError("cannot align 'my secret words' in Klingon")


class _PassThroughNumpy:
    float32 = "float32"

    @staticmethod
    def frombuffer(samples: Any, dtype: Any) -> Any:
        return samples


@pytest.mark.parametrize(
    ("language", "named"), [("English", "English"), ("Klingon secret", "another language")]
)
def test_ac23_an_aligner_refusal_names_no_transcript_text(language: str, named: str) -> None:
    # The adapter without its weights: only what align touches before the refusal.
    models = object.__new__(transformers_models.TransformersSpeechModels)
    models._numpy = _PassThroughNumpy()
    models._aligner_processor = _RefusingAlignerProcessor()

    with pytest.raises(AlignmentFailed) as raised:
        models.align(array("f"), "my secret words", language)

    assert named in str(raised.value)
    assert "secret" not in str(raised.value)
    assert raised.value.__cause__ is None and raised.value.__suppress_context__
