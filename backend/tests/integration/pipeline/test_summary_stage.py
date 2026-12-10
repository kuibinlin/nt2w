"""The `summarise_video` job, with real PostgreSQL and a fake chat model (WI-017 C2, C3; AC-07, AC-08).

The job reads the video's completed transcript, writes the summary outside any
transaction while its heartbeat keeps the lease, and stores it with its success.
"""

import asyncio
import uuid

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from structlog.testing import capture_logs

from nt2w.core.settings import JobSettings
from nt2w.jobs.service import claim_job, enqueue_job, reclaim_expired_leases
from nt2w.jobs.tables import JobStage, JobStatus
from nt2w.jobs.worker import run_job
from nt2w.notifications.credentials import CredentialCipher
from nt2w.notifications.platforms import Platform
from nt2w.notifications.tables import NotificationDelivery
from nt2w.pipeline.summary_stage import summary_work
from nt2w.summaries.chat_model import ChatModelFailed, ChatModelNotReady, ChatModelUnavailable
from nt2w.summaries.tables import Summary
from nt2w.transcription.reconciliation import TimedToken
from nt2w.transcription.segments import Segment
from nt2w.videos.tables import Video
from nt2w.videos.transcripts import Transcript, read_transcript, store_transcript
from tests.integration.conftest import add_discovered_video
from tests.integration.jobs.harness import age_lease, load_job, make_due, wait_until
from tests.integration.notifications.support import add_destination, add_user, follow
from tests.integration.pipeline.fakes import ScriptedChatModel

Sessions = async_sessionmaker[AsyncSession]

TITLE = "A test video"  # as add_discovered_video names it


def transcript(*texts: str) -> Transcript:
    return Transcript(
        language="en",
        segments=tuple(
            Segment(
                text, 1000 * i, 1000 * i + 900, tokens=(TimedToken(text, 1000 * i, 1000 * i + 900),)
            )
            for i, text in enumerate(texts)
        ),
        truncated=False,
        asr_model="test-asr-model",
        aligner_model="test-aligner-model",
    )


RAIN = transcript("It rained all week.", "The reservoirs are full.")

# What the transcription stage stores for audio with no speech in it (music,
# silence): complete, with no segment and no language (spec §19.6).
NO_SPEECH = Transcript(
    language=None,
    segments=(),
    truncated=False,
    asr_model="test-asr-model",
    aligner_model="test-aligner-model",
)


async def add_video(sessions: Sessions, stored: Transcript | None = RAIN) -> uuid.UUID:
    """A video with this transcript stored, or with none."""
    async with sessions.begin() as session:
        video_id = await add_discovered_video(await session.connection(), "AAAAAAAAAAA")
        if stored is not None:
            await store_transcript(session, video_id, stored)
    return video_id


async def enqueue_summary(sessions: Sessions, video_id: uuid.UUID) -> uuid.UUID:
    async with sessions.begin() as session:
        job_id = await enqueue_job(
            session, JobStage.SUMMARISE_VIDEO, f"summarise_video:{video_id}", video_id=video_id
        )
    assert job_id is not None
    return job_id


async def stored_summaries(sessions: Sessions, video_id: uuid.UUID) -> list[str]:
    async with sessions() as session:
        return list(
            await session.scalars(select(Summary.summary_text).where(Summary.video_id == video_id))
        )


async def summarise(
    sessions: Sessions, settings: JobSettings, video_id: uuid.UUID, model: ScriptedChatModel
) -> uuid.UUID:
    """Queue the video's summary job and run it once; return its ID."""
    job_id = await enqueue_summary(sessions, video_id)
    await run_job(sessions, settings, job_id, summary_work(sessions, model))
    return job_id


async def test_c2_a_summary_is_written_and_stored_with_the_jobs_success(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    video_id = await add_video(sessions)
    model = ScriptedChatModel()

    job_id = await summarise(sessions, job_settings, video_id, model)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.SUCCEEDED, 1)
    assert await stored_summaries(sessions, video_id) == ["A summary of the video."]
    assert model.calls == 1
    # The title and the transcript go to the model as data (WI-012).
    assert TITLE in model.prompts[0][1].content
    assert "The reservoirs are full." in model.prompts[0][1].content


async def test_ac07_a_stored_summary_is_reused_without_calling_the_model(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    video_id = await add_video(sessions)
    model = ScriptedChatModel()
    await summarise(sessions, job_settings, video_id, model)

    again = await summarise(sessions, job_settings, video_id, model)

    assert (await load_job(sessions, again)).status == JobStatus.SUCCEEDED
    assert model.calls == 1
    assert len(await stored_summaries(sessions, video_id)) == 1


async def test_c2_the_lease_is_kept_while_the_model_writes(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    video_id = await add_video(sessions)
    job_id = await enqueue_summary(sessions, video_id)
    model = ScriptedChatModel(hold=asyncio.Event())

    worker = asyncio.create_task(
        run_job(sessions, job_settings, job_id, summary_work(sessions, model))
    )
    try:
        await asyncio.wait_for(model.writing.wait(), 10)
        claimed = await load_job(sessions, job_id)

        async def lease_was_extended() -> bool:
            job = await load_job(sessions, job_id)
            assert job.lease_expires_at is not None and claimed.lease_expires_at is not None
            return job.lease_expires_at > claimed.lease_expires_at

        await wait_until(lease_was_extended)
        # No transaction is open while the model writes.
        async with sessions() as session:
            open_transactions = await session.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                    " AND state = 'idle in transaction' AND pid <> pg_backend_pid()"
                )
            )
        assert open_transactions == 0
    finally:
        assert model.hold is not None
        model.hold.set()
    await asyncio.wait_for(worker, 20)

    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED


async def test_c2_a_job_taken_away_while_the_model_writes_stores_nothing(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    video_id = await add_video(sessions)
    job_id = await enqueue_summary(sessions, video_id)
    model = ScriptedChatModel(hold=asyncio.Event())

    worker = asyncio.create_task(
        run_job(sessions, job_settings, job_id, summary_work(sessions, model))
    )
    await asyncio.wait_for(model.writing.wait(), 10)
    await age_lease(sessions, job_id)
    async with sessions.begin() as session:
        await reclaim_expired_leases(session, job_settings)
    await make_due(sessions, job_id)
    async with sessions.begin() as session:
        assert await claim_job(session, job_id, job_settings) is not None
    # The first worker's heartbeat finds the job gone and cancels the model's request.
    await asyncio.wait_for(worker, 10)

    assert await stored_summaries(sessions, video_id) == []
    assert (await load_job(sessions, job_id)).attempts == 2


async def test_ac08_a_model_that_cannot_be_reached_retries_the_summary_only(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    video_id = await add_video(sessions)
    model = ScriptedChatModel(errors=[ChatModelUnavailable("the model server did not answer")])
    job_id = await summarise(sessions, job_settings, video_id, model)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.RETRY_WAIT, 1)
    assert await stored_summaries(sessions, video_id) == []
    async with sessions() as session:
        assert await read_transcript(session, video_id) == RAIN

    await make_due(sessions, job_id)
    await run_job(sessions, job_settings, job_id, summary_work(sessions, model))

    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED
    assert await stored_summaries(sessions, video_id) == ["A summary of the video."]
    async with sessions() as session:
        assert await read_transcript(session, video_id) == RAIN


async def test_c3_a_model_the_server_lacks_postpones_the_job_and_tells_the_operator(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    video_id = await add_video(sessions)
    model = ScriptedChatModel(errors=[ChatModelNotReady("the server has no such model")])

    with capture_logs() as logs:
        job_id = await summarise(sessions, job_settings, video_id, model)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.RETRY_WAIT, 0)
    assert job.last_error is not None and "summary model not ready" in job.last_error
    assert any(entry["log_level"] == "error" and entry.get("model") == model.name for entry in logs)


@pytest.mark.parametrize(
    ("model", "stored"),
    [
        pytest.param(
            ScriptedChatModel(errors=[ChatModelFailed("the reply was cut off")]),
            RAIN,
            id="unusable-reply",
        ),
        pytest.param(ScriptedChatModel(), None, id="no-transcript"),
    ],
)
async def test_c3_a_summary_that_would_fail_again_fails_the_job_at_once(
    sessions: Sessions,
    job_settings: JobSettings,
    model: ScriptedChatModel,
    stored: Transcript | None,
) -> None:
    video_id = await add_video(sessions, stored)

    job_id = await summarise(sessions, job_settings, video_id, model)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.FAILED, 1)
    assert job.last_error is not None and job.last_error.startswith("PermanentJobError")
    assert await stored_summaries(sessions, video_id) == []


@pytest.mark.parametrize(
    "stored",
    [NO_SPEECH, transcript()],
    ids=["no-language", "with-a-language"],
)
async def test_wi017_a_summary_job_for_a_video_with_no_speech_finishes_with_nothing_to_do(
    sessions: Sessions, job_settings: JobSettings, stored: Transcript
) -> None:
    """A job queued for such a video before the fix: nothing failed, so nothing is recorded as failed."""
    video_id = await add_video(sessions, stored)
    async with sessions() as session:
        channel_id = await session.scalar(select(Video.channel_id).where(Video.id == video_id))
    assert channel_id is not None
    follower = await add_user(sessions, "follower")
    await follow(sessions, follower, channel_id)
    cipher = CredentialCipher(SecretStr(Fernet.generate_key().decode()))
    await add_destination(sessions, cipher, follower, Platform.TELEGRAM)
    model = ScriptedChatModel()

    job_id = await summarise(sessions, job_settings, video_id, model)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts, job.last_error) == (JobStatus.SUCCEEDED, 1, None)
    assert model.calls == 0
    assert await stored_summaries(sessions, video_id) == []
    async with sessions() as session:
        deliveries = await session.scalars(
            select(NotificationDelivery.id).where(NotificationDelivery.video_id == video_id)
        )
        assert list(deliveries) == []
