"""Qwen3-ASR and Qwen3-ForcedAligner loaded through Hugging Face transformers (ADR-0001): the speech models in use.

Ported from Dongle's `qwen_torch.py` (spec §19.4, §19.5). PyTorch, transformers
and numpy are installed only in the `asr/` environment (spec §18.2), and are
imported when the models are loaded, so that the API and the other workers
never load them. Recognition and alignment need the weights, so unit tests
cannot run them; the choices around them are plain functions, tested on their own.
"""

import importlib.util
from collections.abc import Collection, Sequence
from typing import Any

import structlog

from nt2w.asr.speech_models import (
    AlignedWord,
    AlignmentFailed,
    Recognition,
    Samples,
    SpeechModelsOnce,
    TranscriptionError,
)
from nt2w.core.settings import ENVIRONMENT_PREFIX, JobSettings
from nt2w.transcription.chunk_transcripts import LANGUAGE_CODES
from nt2w.transcription.chunking import SAMPLE_RATE

logger = structlog.stdlib.get_logger(__name__)

ALIGNER_MODEL = "Qwen/Qwen3-ForcedAligner-0.6B"

# The settings name the models as upstream does; transformers loads their "-hf"
# checkpoints. Pinned revisions are commits of the "-hf" repositories.
TRANSFORMERS_CHECKPOINTS = {
    "Qwen/Qwen3-ASR-0.6B": "Qwen/Qwen3-ASR-0.6B-hf",
    "Qwen/Qwen3-ASR-1.7B": "Qwen/Qwen3-ASR-1.7B-hf",
    ALIGNER_MODEL: "Qwen/Qwen3-ForcedAligner-0.6B-hf",
}

# The libraries only the asr/ environment installs (spec §18.2).
MODEL_LIBRARIES = ("numpy", "torch", "transformers")

# New tokens a chunk may produce: generous for fast speech, and a stop for a
# model that has started repeating itself (spec §19.4; mlx-qwen3-asr's budget).
TOKENS_PER_SECOND = 12
MIN_NEW_TOKENS = 128


def transformers_speech_models(settings: JobSettings) -> SpeechModelsOnce:
    """The configured models, to be loaded on first use; refused unless both revisions are pinned.

    Raises:
        TranscriptionError: a revision is not set, naming its variable.
    """
    model_revision = settings.transcription_model_revision
    aligner_revision = settings.transcription_aligner_revision
    if model_revision is None:
        raise _not_pinned("TRANSCRIPTION_MODEL_REVISION")
    if aligner_revision is None:
        raise _not_pinned("TRANSCRIPTION_ALIGNER_REVISION")
    return SpeechModelsOnce(
        asr_model=f"{settings.transcription_model}@{model_revision}",
        aligner_model=f"{ALIGNER_MODEL}@{aligner_revision}",
        load=lambda: TransformersSpeechModels(
            settings.transcription_model,
            model_revision=model_revision,
            aligner_revision=aligner_revision,
            device=settings.transcription_device,
        ),
    )


def missing_model_libraries() -> list[str]:
    """The model libraries this environment lacks, found without importing them (they are heavy)."""
    return [name for name in MODEL_LIBRARIES if importlib.util.find_spec(name) is None]


def _not_pinned(variable: str) -> TranscriptionError:
    return TranscriptionError(
        f"{ENVIRONMENT_PREFIX}{variable} is not set: pin the model's commit before loading it"
    )


def transformers_checkpoint(model: str) -> str:
    return TRANSFORMERS_CHECKPOINTS[model]


def choose_device(requested: str, *, gpus: Collection[str]) -> str:
    """The device to run on, given the GPUs PyTorch can use here (`cuda`, `mps`).

    `auto` takes a CUDA GPU if there is one, else a Mac's GPU (`mps`, for a
    worker running natively there: about 18x real time against 7x on the same
    Mac's CPU, WI-023), else the CPU.
    """
    if requested == "auto":
        for gpu in ("cuda", "mps"):
            if gpu in gpus:
                return gpu
        return "cpu"
    if requested != "cpu" and requested not in gpus:
        raise TranscriptionError(
            f"{ENVIRONMENT_PREFIX}TRANSCRIPTION_DEVICE is {requested}, "
            "but PyTorch cannot use that GPU here"
        )
    return requested


def choose_dtype(device: str) -> str:
    """bfloat16 on a CUDA GPU halves the memory (not validated); float32 elsewhere.

    On a CPU bfloat16 is often slow. On a Mac's GPU (`mps`) float32 is what
    was measured and checked against the video (WI-023); bfloat16 there is not.
    """
    return "bfloat16" if device == "cuda" else "float32"


def max_new_tokens(audio_ms: int) -> int:
    """The token budget for a chunk of this length."""
    tokens_for_audio = -(-audio_ms * TOKENS_PER_SECOND // 1000)  # rounded up
    return max(MIN_NEW_TOKENS, tokens_for_audio + 32)


def stopped_at_token_limit(
    generated: Sequence[int], limit: int, end_token_ids: Sequence[int]
) -> bool:
    """Whether generation used its whole budget without ending: the text may be cut short (AC-29)."""
    return len(generated) >= limit and generated[-1] not in end_token_ids


class TransformersSpeechModels:
    """The recogniser and the aligner, loaded and moved to the device when constructed."""

    def __init__(
        self, model: str, *, model_revision: str, aligner_revision: str, device: str
    ) -> None:
        try:
            import numpy
            import torch
            import transformers
        except ImportError as error:
            raise TranscriptionError(
                "PyTorch, transformers or numpy is missing: the transcription worker runs in "
                "the asr/ environment"
            ) from error
        self._numpy: Any = numpy
        self._torch: Any = torch
        gpus = []
        if torch.cuda.is_available():
            gpus.append("cuda")
        if torch.backends.mps.is_available():
            gpus.append("mps")
        self._device = choose_device(device, gpus=gpus)
        dtype_name = choose_dtype(self._device)
        dtype = getattr(torch, dtype_name)
        # How an operator sees that the worker found the GPU (ADR-0026).
        logger.info("speech models loading", device=self._device, dtype=dtype_name)

        checkpoint = transformers_checkpoint(model)
        self._processor: Any = transformers.AutoProcessor.from_pretrained(
            checkpoint, revision=model_revision
        )
        self._model: Any = transformers.AutoModelForMultimodalLM.from_pretrained(
            checkpoint, revision=model_revision, dtype=dtype
        )
        self._model.to(self._device).eval()

        aligner_checkpoint = transformers_checkpoint(ALIGNER_MODEL)
        self._aligner_processor: Any = transformers.AutoProcessor.from_pretrained(
            aligner_checkpoint, revision=aligner_revision
        )
        self._aligner: Any = transformers.AutoModelForTokenClassification.from_pretrained(
            aligner_checkpoint, revision=aligner_revision, dtype=dtype
        )
        self._aligner.to(self._device).eval()

    def recognise(self, samples: Samples) -> Recognition:
        audio = self._numpy.frombuffer(samples, dtype=self._numpy.float32)
        inputs = self._processor.apply_transcription_request(audio=audio, language=None)
        inputs = inputs.to(self._model.device, self._model.dtype)
        limit = max_new_tokens(len(samples) * 1000 // SAMPLE_RATE)
        with self._torch.inference_mode():
            output = self._model.generate(**inputs, max_new_tokens=limit)
        generated = output[:, inputs["input_ids"].shape[1] :]  # without the prompt
        parsed = self._processor.decode(generated, return_format="parsed")[0]
        truncated = stopped_at_token_limit(
            generated[0].tolist(), limit, _as_list(self._model.generation_config.eos_token_id)
        )
        return Recognition(parsed["transcription"], parsed["language"] or None, truncated)

    def align(self, samples: Samples, text: str, language: str) -> list[AlignedWord]:
        audio = self._numpy.frombuffer(samples, dtype=self._numpy.float32)
        try:
            inputs, word_lists = self._aligner_processor.prepare_forced_aligner_inputs(
                audio=audio, transcript=text, language=language
            )
            inputs = inputs.to(self._aligner.device, self._aligner.dtype)
            with self._torch.inference_mode():
                logits = self._aligner(**inputs).logits
            items = self._aligner_processor.decode_forced_alignment(
                logits=logits,
                input_ids=inputs["input_ids"],
                word_lists=word_lists,
                timestamp_token_id=self._aligner.config.timestamp_token_id,
            )[0]
        except ValueError as error:  # e.g. a language the aligner does not support (spec §19.5)
            # Its message may quote the transcript, which is kept out of errors and
            # logs; the language is named only when it is one NT2W knows, since
            # the recogniser wrote it.
            named = language if language in LANGUAGE_CODES else "another language"
            raise AlignmentFailed(
                f"the forced aligner cannot time this speech in {named} ({type(error).__name__})"
            ) from None
        return [
            AlignedWord(item["text"], float(item["start_time"]), float(item["end_time"]))
            for item in items
        ]


def _as_list(token_ids: int | list[int] | None) -> list[int]:
    if token_ids is None:
        return []
    return [token_ids] if isinstance(token_ids, int) else list(token_ids)
