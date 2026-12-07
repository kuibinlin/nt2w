"""WI-012 C7: no summary can be written until a model is configured (OD-12, ADR-0005)."""

import pytest
from pydantic import SecretStr

from n2watch.core.settings import Settings
from n2watch.summaries.service import SummaryModelNotConfigured, chat_model_from_settings
from tests.conftest import UNREACHABLE_DATABASE_URL


def test_c7_without_a_model_no_chat_model_is_built() -> None:
    settings = Settings(database_url=SecretStr(UNREACHABLE_DATABASE_URL))

    with pytest.raises(SummaryModelNotConfigured, match="N2WATCH_SUMMARY_MODEL"):
        chat_model_from_settings(settings)


def test_c7_the_configured_model_and_context_are_used() -> None:
    settings = Settings(
        database_url=SecretStr(UNREACHABLE_DATABASE_URL),
        summary_model="example-model:7b-q4",
        summary_context_tokens=16_384,
    )

    chat_model = chat_model_from_settings(settings)

    assert chat_model.name == "example-model:7b-q4"
    assert chat_model.context_tokens == 16_384
