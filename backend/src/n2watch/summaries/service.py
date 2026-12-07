"""Summaries: written once per video, language and configuration, then reused (FR-08, FR-11).

The summary job (M3 slice 7) uses the three steps in order, like the job
functions of `n2watch.jobs.service`, which also work inside the caller's
transaction and never commit:

1. `find_summary`, in a short transaction: if the summary exists, reuse it and stop;
2. `write_summary`, outside any transaction, since the model takes minutes;
3. `store_summary`, in the transaction that also completes the job under its
   lease and schedules the next stage, so that a worker that lost its job
   stores nothing and a stored summary always has its successor.

`chat_model_from_settings` builds the chat model once per worker.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import structlog
from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.core.settings import ENVIRONMENT_PREFIX, Settings
from n2watch.summaries.chat_model import ChatModel
from n2watch.summaries.openai_compatible import OpenAICompatibleChatModel
from n2watch.summaries.summarising import configuration_key, summarise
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


@dataclass(frozen=True)
class StoredSummary:
    id: uuid.UUID
    video_id: uuid.UUID
    language: str
    configuration_key: str
    summary_text: str
    created_at: datetime


def chat_model_from_settings(settings: Settings) -> ChatModel:
    """The configured chat model. The one place a summary provider is chosen (ADR-0006)."""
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


async def find_summary(
    session: AsyncSession, chat_model: ChatModel, transcript: CompletedTranscript
) -> StoredSummary | None:
    """The summary this model would write for this transcript, if it is stored already."""
    summary = await session.scalar(_this_summary(chat_model, transcript))
    return None if summary is None else _stored(summary)


async def has_any_summary(session: AsyncSession, video_id: uuid.UUID) -> bool:
    """Whether the video has a summary, from any model or prompt (the pipeline's check, WI-017)."""
    found = await session.scalar(select(Summary.id).where(Summary.video_id == video_id).limit(1))
    return found is not None


async def write_summary(chat_model: ChatModel, transcript: CompletedTranscript) -> str:
    """Ask the model for the transcript's summary. Call it outside any transaction.

    Raises:
        SummaryImpossible: the transcript cannot be summarised with this configuration.
        ChatModelError: the model gave no usable reply.
    """
    return await summarise(
        chat_model, transcript.title, transcript.language, transcript.segment_texts
    )


async def store_summary(
    session: AsyncSession, chat_model: ChatModel, transcript: CompletedTranscript, summary_text: str
) -> StoredSummary:
    """Store the summary unless one is stored already, and return whichever is stored.

    If another worker stored the same summary meanwhile, the unique constraint
    keeps its row and both get it.
    """
    await session.execute(
        insert(Summary)
        .values(
            video_id=transcript.video_id,
            language=transcript.language,
            configuration_key=configuration_key(chat_model, transcript.segment_texts),
            summary_text=summary_text,
        )
        .on_conflict_do_nothing(index_elements=["video_id", "language", "configuration_key"])
    )
    stored = (await session.scalars(_this_summary(chat_model, transcript))).one()
    logger.info("summary stored", video_id=str(transcript.video_id), model=chat_model.name)
    return _stored(stored)


def _this_summary(chat_model: ChatModel, transcript: CompletedTranscript) -> Select[Summary]:
    return select(Summary).where(
        Summary.video_id == transcript.video_id,
        Summary.language == transcript.language,
        Summary.configuration_key == configuration_key(chat_model, transcript.segment_texts),
    )


def _stored(summary: Summary) -> StoredSummary:
    return StoredSummary(
        id=summary.id,
        video_id=summary.video_id,
        language=summary.language,
        configuration_key=summary.configuration_key,
        summary_text=summary.summary_text,
        created_at=summary.created_at,
    )
