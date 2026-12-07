"""Summaries: written once per video, language and configuration, then reused (FR-08, FR-11).

The pipeline worker (M3 slice 7) builds the chat model once with
`chat_model_from_settings` and calls `summarise_video` for each completed
transcript. Calling it again for the same video does no model work.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.core.settings import ENVIRONMENT_PREFIX, Settings
from n2watch.summaries.chat_model import ChatModel
from n2watch.summaries.openai_compatible import OpenAICompatibleChatModel
from n2watch.summaries.summarising import configuration_key, write_summary
from n2watch.summaries.tables import Summary

logger = structlog.stdlib.get_logger(__name__)


class SummaryModelNotConfigured(Exception):
    """No summary model is set, so no summary can be written (OD-12)."""


@dataclass(frozen=True)
class CompletedTranscript:
    """What the summary stage needs of a video whose transcript is complete."""

    video_id: uuid.UUID
    title: str
    language: str  # the transcript's language code, "en" or "zh"
    segment_texts: Sequence[str]  # in segment order


def chat_model_from_settings(settings: Settings) -> ChatModel:
    """The configured chat model. The one place a summary provider is chosen (ADR-0005)."""
    if settings.summary_model is None:
        raise SummaryModelNotConfigured(
            f"{ENVIRONMENT_PREFIX}SUMMARY_MODEL is not set: no summary model is chosen yet"
        )
    return OpenAICompatibleChatModel(
        base_url=str(settings.summary_base_url),
        name=settings.summary_model,
        context_tokens=settings.summary_context_tokens,
        timeout_seconds=settings.summary_timeout_seconds,
    )


async def summarise_video(
    session: AsyncSession, chat_model: ChatModel, transcript: CompletedTranscript
) -> Summary:
    """The video's summary in its transcript's language for this configuration, written first if missing.

    The model runs outside any transaction. If another worker stores the same
    summary meanwhile, the constraint keeps one row and both callers get it.
    Give a session made with `expire_on_commit=False`, as the API's are, since
    the summary is returned after its transaction ends.

    Raises:
        SummaryImpossible: the transcript cannot be summarised with this configuration.
        ChatModelError: the model gave no usable reply; nothing is stored.
    """
    key = configuration_key(chat_model)
    this_summary = select(Summary).where(
        Summary.video_id == transcript.video_id,
        Summary.language == transcript.language,
        Summary.configuration_key == key,
    )
    async with session.begin():
        existing = await session.scalar(this_summary)
    if existing is not None:
        logger.info("summary reused", video_id=str(transcript.video_id))
        return existing

    summary_text = await write_summary(
        chat_model, transcript.title, transcript.language, transcript.segment_texts
    )

    async with session.begin():
        await session.execute(
            insert(Summary)
            .values(
                video_id=transcript.video_id,
                language=transcript.language,
                configuration_key=key,
                summary_text=summary_text,
            )
            .on_conflict_do_nothing(index_elements=["video_id", "language", "configuration_key"])
        )
        # Ours, or the one another worker stored first.
        stored = (await session.scalars(this_summary)).one()
    logger.info("summary written", video_id=str(transcript.video_id), model=chat_model.name)
    return stored
