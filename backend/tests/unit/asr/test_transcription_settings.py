"""C7 (WI-014): the transcription settings have the decided defaults and refuse what cannot be right."""

import pytest

from nt2w.core.settings import SettingsError, load_job_settings


@pytest.fixture(autouse=True)
def _job_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NT2W_DATABASE_URL", "postgresql+psycopg://nt2w@postgres/nt2w")
    monkeypatch.setenv("NT2W_REDIS_URL", "redis://redis:6379/0")


def test_c7_defaults_are_the_decided_ones() -> None:
    settings = load_job_settings()

    assert settings.transcription_model == "Qwen/Qwen3-ASR-0.6B"  # ADR-0008, OD-03
    assert settings.transcription_model_revision is None
    assert settings.transcription_aligner_revision is None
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
