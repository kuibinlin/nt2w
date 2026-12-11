"""WI-012 C7: summaries use the configured model, qwen3:4b-instruct unless the operator sets another (ADR-0027, ADR-0028)."""

from pydantic import SecretStr

from nt2w.core.settings import Settings
from nt2w.summaries.service import chat_model_from_settings
from tests.conftest import UNREACHABLE_DATABASE_URL


def test_c7_without_a_setting_the_default_model_is_used() -> None:
    settings = Settings(database_url=SecretStr(UNREACHABLE_DATABASE_URL))

    chat_model = chat_model_from_settings(settings)

    assert chat_model is not None
    assert chat_model.name == "qwen3:4b-instruct"
    assert chat_model.context_tokens == 8192


def test_c7_the_configured_model_and_context_are_used() -> None:
    settings = Settings(
        database_url=SecretStr(UNREACHABLE_DATABASE_URL),
        summary_model="example-model:7b-q4",
        summary_context_tokens=16_384,
    )

    chat_model = chat_model_from_settings(settings)

    assert chat_model is not None
    assert chat_model.name == "example-model:7b-q4"
    assert chat_model.context_tokens == 16_384


def test_c7_an_empty_model_switches_summaries_off() -> None:
    """ADR-0028: `NT2W_SUMMARY_MODEL=` in .env, as Compose passes it."""
    settings = Settings(database_url=SecretStr(UNREACHABLE_DATABASE_URL), summary_model="")

    assert settings.summary_model is None
    assert chat_model_from_settings(settings) is None
