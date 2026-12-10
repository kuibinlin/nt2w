"""The `summarise_video` job: write the summary of a video's completed transcript, once (FR-11, FR-08).

It follows the three steps of `summaries.service`: find a stored summary, and
if there is none, write one with the model outside any transaction while the
job's heartbeat keeps its lease, then store it in the transaction that
completes the job. The model's reply is awaited on the event loop, so the
heartbeat keeps beating, and a lost lease cancels the request.

The video's notification deliveries are queued in that same transaction, so
a stored summary never lacks them (spec §17.3, FR-15).

A video with no speech has nothing to summarise. The transcription stage
queues no summary job for it; one queued all the same finishes with nothing
stored and nothing announced.
"""

import uuid
from functools import partial

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.jobs.service import JobPostponed, Lease, PermanentJobError
from nt2w.jobs.worker import SaveResult, Work
from nt2w.notifications.deliveries import enqueue_deliveries
from nt2w.summaries.chat_model import ChatModel, ChatModelFailed, ChatModelNotReady
from nt2w.summaries.service import (
    CompletedTranscript,
    find_summary,
    store_summary,
    write_summary,
)
from nt2w.summaries.summarising import SummaryImpossible
from nt2w.videos.transcripts import read_transcript, read_video

logger = structlog.stdlib.get_logger(__name__)


def summary_work(sessions: async_sessionmaker[AsyncSession], chat_model: ChatModel) -> Work:
    """The work of a `summarise_video` job, for the queue's worker (`jobs.worker.run_job`).

    A stored summary is reused without calling the model (AC-07); only the
    deliveries it lacks are queued (FR-08). A model the
    server does not have postpones the job and is logged as an error for the
    operator; a reply that is unusable, or a transcript that cannot be
    summarised, fails the job at once; a model that cannot be reached is retried.
    """

    async def summarise_job(lease: Lease) -> SaveResult | None:
        async with sessions() as session:
            transcript = await _completed_transcript(session, lease)
            if transcript is None:
                # No speech: nothing to summarise or announce, and nothing went wrong.
                return None
            if await find_summary(session, chat_model, transcript) is not None:
                return partial(next_after_summary, video_id=transcript.video_id)

        try:
            summary_text = await write_summary(chat_model, transcript)
        except ChatModelNotReady as error:
            # Every summary fails the same way until the operator fixes the
            # server, so this one waits instead of using up its attempts.
            logger.error(
                "the summary model is not ready; summaries wait until it is",
                model=chat_model.name,
                error=str(error),
            )
            raise JobPostponed(f"summary model not ready: {error}") from error
        except (ChatModelFailed, SummaryImpossible) as error:
            raise PermanentJobError(f"no summary: {error!r}") from error

        async def store_and_queue_deliveries(session: AsyncSession) -> None:
            await store_summary(session, chat_model, transcript, summary_text)
            await next_after_summary(session, transcript.video_id)

        return store_and_queue_deliveries

    return summarise_job


async def next_after_summary(session: AsyncSession, video_id: uuid.UUID) -> None:
    """What follows a video's summary, in the caller's transaction: its deliveries (WI-022)."""
    await enqueue_deliveries(session, video_id)


async def _completed_transcript(session: AsyncSession, lease: Lease) -> CompletedTranscript | None:
    """What the summary needs of the job's video, or None if its transcript has no speech.

    Raises:
        PermanentJobError: the job names no video, or its video has no complete transcript.
    """
    if lease.video_id is None:
        raise PermanentJobError("a summarise_video job must name its video")
    video_id = lease.video_id
    video = await read_video(session, video_id)
    transcript = await read_transcript(session, video_id)
    if video is None or transcript is None:
        raise PermanentJobError(f"video {video_id} has no complete transcript to summarise")
    if not transcript.segments:
        logger.info(
            "the video has no speech, so there is nothing to summarise", video_id=str(video_id)
        )
        return None
    if transcript.language is None:
        raise PermanentJobError(f"video {video_id}'s transcript has no language to summarise in")
    return CompletedTranscript(
        video_id=video_id,
        title=video.title or "",
        language=transcript.language,
        segment_texts=[segment.text for segment in transcript.segments],
    )
