"""C7 (WI-014): the transcription settings have the decided defaults and refuse what cannot be right."""

import pytest

from n2watch.core.settings import SettingsError, load_job_settings


@pytest.fixture(autouse=True)
def _job_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("N2WATCH_DATABASE_URL", "postgresql+psycopg://n2watch@postgres/n2watch")
    monkeypatch.setenv("N2WATCH_REDIS_URL", "redis://redis:6379/0")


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
        ("N2WATCH_TRANSCRIPTION_MODEL", "Qwen/Qwen3-ASR-7B"),
        ("N2WATCH_TRANSCRIPTION_MODEL_REVISION", "main"),
        ("N2WATCH_TRANSCRIPTION_ALIGNER_REVISION", "0123abc"),
        ("N2WATCH_TRANSCRIPTION_DEVICE", "mps"),
        ("N2WATCH_TRANSCRIPTION_CHUNK_SECONDS", "181"),
        ("N2WATCH_TRANSCRIPTION_MAX_SEGMENT_SECONDS", "4"),
        ("N2WATCH_TRANSCRIPTION_DECODE_TIMEOUT_SECONDS", "0"),
    ],
)
def test_c7_a_value_that_cannot_be_right_names_its_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv(variable, value)

    with pytest.raises(SettingsError, match=variable):
        load_job_settings()
