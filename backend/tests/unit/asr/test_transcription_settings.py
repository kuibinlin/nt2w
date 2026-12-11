"""C7 (WI-014): the transcription settings have the decided defaults and refuse what cannot be right."""

import pytest

from nt2w.core.settings import (
    TESTED_ALIGNER_REVISION,
    TESTED_MODEL_REVISIONS,
    SettingsError,
    load_job_settings,
)


@pytest.fixture(autouse=True)
def _job_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NT2W_DATABASE_URL", "postgresql+psycopg://nt2w@postgres/nt2w")
    monkeypatch.setenv("NT2W_REDIS_URL", "redis://redis:6379/0")


def test_c7_defaults_are_the_decided_ones() -> None:
    settings = load_job_settings()

    assert settings.transcription_model == "Qwen/Qwen3-ASR-0.6B"  # ADR-0008, OD-03
    # The commits NT2W was tested with (ADR-0028).
    assert settings.transcription_model_revision == "7f1569a48a89f3e3f4dc3a5c9d28bddd903bc76c"
    assert settings.transcription_aligner_revision == "c07281df297b9905d24a508279258cccf987a064"
    assert settings.transcription_device == "auto"
    assert settings.transcription_chunk_seconds == 60  # spec §19.3
    assert settings.transcription_max_segment_seconds == 30  # spec §19.7, OD-17


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("NT2W_TRANSCRIPTION_MODEL", "Qwen/Qwen3-ASR-7B"),
        ("NT2W_TRANSCRIPTION_MODEL_REVISION", "main"),
        ("NT2W_TRANSCRIPTION_ALIGNER_REVISION", "0123abc"),
        ("NT2W_TRANSCRIPTION_DEVICE", "tpu"),
        ("NT2W_TRANSCRIPTION_CHUNK_SECONDS", "181"),
        ("NT2W_TRANSCRIPTION_MAX_SEGMENT_SECONDS", "4"),
        ("NT2W_TRANSCRIPTION_DECODE_TIMEOUT_SECONDS", "0"),
    ],
)
def test_c7_a_value_that_cannot_be_right_names_its_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable):
        load_job_settings()


def test_c7_a_revision_the_operator_sets_replaces_the_tested_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    other = "0123456789abcdef0123456789abcdef01234567"
    monkeypatch.setenv("NT2W_TRANSCRIPTION_MODEL_REVISION", other)
    monkeypatch.setenv("NT2W_TRANSCRIPTION_ALIGNER_REVISION", other)

    settings = load_job_settings()

    assert settings.transcription_model_revision == other
    assert settings.transcription_aligner_revision == other


def test_c7_a_model_with_no_tested_commit_gets_no_revision(monkeypatch: pytest.MonkeyPatch) -> None:
    """The 0.6B model's commit would not exist in the 1.7B repository: the worker must refuse instead."""
    monkeypatch.setenv("NT2W_TRANSCRIPTION_MODEL", "Qwen/Qwen3-ASR-1.7B")

    settings = load_job_settings()

    assert "Qwen/Qwen3-ASR-1.7B" not in TESTED_MODEL_REVISIONS
    assert settings.transcription_model_revision is None
    assert settings.transcription_aligner_revision == TESTED_ALIGNER_REVISION
