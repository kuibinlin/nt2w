"""WI-015 AC-02, AC-03, C6 to C9: following a channel runs its own initial sync, once, through a discovery job.

The job's work runs here directly, under a lease taken in PostgreSQL, with
fake upload sources at YouTube's edge.
"""

import uuid
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.accounts.tables import User, UserRole, UserStatus
from nt2w.channels import service
from nt2w.channels.links import ChannelPage
from nt2w.channels.sync_job import run_sync
from nt2w.channels.tables import (
    Subscription,
    SyncRequest,
    SyncRun,
    SyncStatus,
    SyncTrigger,
)
from nt2w.channels.youtube import FoundChannel
from nt2w.core.settings import JobSettings
from nt2w.discovery.sources import SourceUnavailable, TooManyUploads, Upload, UploadList
from nt2w.discovery.windows import Publication, initial_sync_window
from nt2w.jobs.service import Lease, claim_job, complete_job, reclaim_expired_leases
from nt2w.jobs.tables import JobStage, JobStatus, OutboxEvent, ProcessingJob
from nt2w.jobs.worker import SaveResult, run_job
from nt2w.videos.tables import Video

Sessions = async_sessionmaker[AsyncSession]

SINGAPORE = ZoneInfo("Asia/Singapore")
FOLLOWS_PER_HOUR = 20
CHANNEL_ID = "UCtestchannel0000000000a"

# The specification's example: a first sync starting 7 Dec 2026 at 20:46 SGT.
WINDOW_START = datetime(2026, 12, 4, 16, 0, tzinfo=UTC)
WINDOW_END = datetime(2026, 12, 7, 12, 46, tzinfo=UTC)


class FakeSource:
    """An upload source that answers from a list, or fails, and counts the questions."""

    def __init__(self, uploads: list[Upload], failure: Exception | None = None) -> None:
        self.uploads = uploads
        self.failure = failure
        self.asked = 0
        self.before_answering: Callable[[], Coroutine[Any, Any, None]] | None = None

    async def uploads_since(self, youtube_channel_id: str, since: datetime) -> UploadList:
        self.asked += 1
        if self.before_answering is not None:
            await self.before_answering()
        if self.failure is not None:
            raise self.failure
        return UploadList(list(self.uploads), complete=True)


def upload(video_id: str, published_at: datetime) -> Upload:
    return Upload(video_id, f"Video {video_id}", Publication.exact(published_at))


# An upload inside the specification's example window. A run's own window is
# counted back from today's date, so a test that needs this upload saved gives
# its run the example window (only_run_in_spec_window); otherwise the test
# would pass only for a few days.
INSIDE = [upload("AAAAAAAAAAA", datetime(2026, 12, 6, 3, 0, tzinfo=UTC))]


class NoYouTube:
    """A channel resolver for links that are already channel IDs: YouTube is never asked."""

    async def resolve(self, page: ChannelPage) -> FoundChannel:
        raise AssertionError("YouTube was asked")


async def add_user(sessions: Sessions, username: str) -> uuid.UUID:
    async with sessions.begin() as session:
        user = User(
            username=username,
            email=f"{username}@example.invalid",
            password_hash="not a real hash",
            role=UserRole.USER,
            status=UserStatus.ACTIVE,
        )
        session.add(user)
    return user.id


async def follow(sessions: Sessions, user_id: uuid.UUID) -> Subscription:
    async with sessions() as session:
        return await service.follow_channel(
            session,
            NoYouTube(),
            user_id,
            CHANNEL_ID,
            SINGAPORE,
            channel_limit=10,
            follows_per_hour=10,
        )


async def runs_of(sessions: Sessions, subscription_id: uuid.UUID) -> list[SyncRun]:
    async with sessions() as session:
        return list(
            await session.scalars(
                select(SyncRun)
                .where(SyncRun.subscription_id == subscription_id)
                .order_by(SyncRun.started_at, SyncRun.id)
            )
        )


async def only_run(sessions: Sessions, subscription_id: uuid.UUID) -> SyncRun:
    [run] = await runs_of(sessions, subscription_id)
    return run


async def load(sessions: Sessions, table: Any, row_id: uuid.UUID) -> Any:
    async with sessions() as session:
        return await session.get_one(table, row_id)


async def set_spec_window(sessions: Sessions, run_id: uuid.UUID) -> None:
    """Make the run's window the specification's example, as if it had started then."""
    async with sessions.begin() as session:
        await session.execute(
            update(SyncRun)
            .where(SyncRun.id == run_id)
            .values(window_start=WINDOW_START, window_end=WINDOW_END)
        )


async def only_run_in_spec_window(sessions: Sessions, subscription_id: uuid.UUID) -> SyncRun:
    """The subscription's only run, with the specification's example as its window."""
    await set_spec_window(sessions, (await only_run(sessions, subscription_id)).id)
    return await only_run(sessions, subscription_id)


async def run_discovery(
    sessions: Sessions, settings: JobSettings, job_id: uuid.UUID, source: FakeSource
) -> None:
    """One delivery of the discovery job's message to a worker."""
    await run_job(sessions, settings, job_id, partial(run_sync, sessions, settings, [source]))


async def make_due(sessions: Sessions, job_id: uuid.UUID, *, attempts: int | None = None) -> None:
    """Make a job waiting to be retried due now, as if its backoff had passed."""
    values: dict[str, Any] = {"available_at": func.now()}
    if attempts is not None:
        values["attempts"] = attempts
    async with sessions.begin() as session:
        await session.execute(
            update(ProcessingJob).where(ProcessingJob.id == job_id).values(values)
        )


async def set_enabled(
    sessions: Sessions, user_id: uuid.UUID, subscription_id: uuid.UUID, enabled: bool
) -> None:
    async with sessions() as session:
        await service.set_subscription_enabled(
            session, user_id, subscription_id, enabled, SINGAPORE, follows_per_hour=FOLLOWS_PER_HOUR
        )


async def count(sessions: Sessions, statement: Any) -> int:
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(statement)) or 0


def processing_jobs() -> Any:
    return select(ProcessingJob).where(ProcessingJob.stage == JobStage.PROCESS_VIDEO).subquery()


async def test_c6_following_a_channel_writes_its_run_and_discovery_job_together(
    sessions: Sessions,
) -> None:
    user_id = await add_user(sessions, "first")

    subscription = await follow(sessions, user_id)

    run = await only_run(sessions, subscription.id)
    assert (run.user_id, run.channel_id, run.status) == (
        user_id,
        subscription.channel_id,
        SyncStatus.PENDING,
    )
    request = await load(sessions, SyncRequest, run.request_id)
    assert (request.user_id, request.trigger_type, request.subscription_id) == (
        user_id,
        SyncTrigger.INITIAL,
        subscription.id,
    )
    # The window is frozen when the run is asked for: three local dates ending then.
    assert initial_sync_window(run.started_at, SINGAPORE) == initial_sync_window(
        run.window_end, SINGAPORE
    )
    assert run.window_end == run.started_at
    assert run.window_start == initial_sync_window(run.started_at, SINGAPORE).start
    job = await load(sessions, ProcessingJob, run.job_id)
    assert (job.stage, job.status) == (JobStage.DISCOVERY, JobStatus.QUEUED)
    assert await load(sessions, OutboxEvent, run.job_id) is not None
    assert subscription.initial_sync_completed_at is None


async def test_ac02_the_first_sync_saves_only_videos_from_its_three_dates_up_to_run_start(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    subscription = await follow(sessions, await add_user(sessions, "first"))
    run = await only_run(sessions, subscription.id)
    await set_spec_window(sessions, run.id)
    source = FakeSource(
        [
            upload("OLDERxxxxxx", WINDOW_START - timedelta(seconds=1)),  # 4 Dec 23:59:59 SGT
            upload("FIRSTxxxxxx", WINDOW_START),  # 5 Dec 00:00 SGT
            upload("LASTxxxxxxx", WINDOW_END - timedelta(seconds=1)),
            upload("FUTURExxxxx", WINDOW_END),  # at run start: the window's end is exclusive
        ]
    )

    await run_discovery(sessions, job_settings, run.job_id, source)

    async with sessions() as session:
        saved = set(await session.scalars(select(Video.youtube_video_id)))
    assert saved == {"FIRSTxxxxxx", "LASTxxxxxxx"}
    assert await count(sessions, processing_jobs()) == 2
    run = await load(sessions, SyncRun, run.id)
    assert (run.status, run.discovered_count, run.last_error) == (SyncStatus.SUCCEEDED, 2, None)
    assert run.completed_at is not None
    marked = await load(sessions, Subscription, subscription.id)
    assert marked.initial_sync_completed_at is not None
    assert marked.last_successful_discovery_at == WINDOW_END
    assert (await load(sessions, ProcessingJob, run.job_id)).status == JobStatus.SUCCEEDED


async def test_ac03_a_later_subscription_gets_its_own_initial_sync_and_reuses_the_videos(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    first = await follow(sessions, await add_user(sessions, "first"))
    first_run = await only_run_in_spec_window(sessions, first.id)
    await run_discovery(sessions, job_settings, first_run.job_id, FakeSource(INSIDE))

    second = await follow(sessions, await add_user(sessions, "second"))
    second_run = await only_run_in_spec_window(sessions, second.id)

    assert second_run.id != first_run.id
    assert second_run.job_id != first_run.job_id
    assert second_run.status == SyncStatus.PENDING
    assert (await load(sessions, Subscription, second.id)).initial_sync_completed_at is None

    await run_discovery(sessions, job_settings, second_run.job_id, FakeSource(INSIDE))

    assert (await load(sessions, Subscription, second.id)).initial_sync_completed_at is not None
    assert await count(sessions, select(Video).subquery()) == 1
    assert await count(sessions, processing_jobs()) == 1  # processing is reused, not repeated


async def test_c6_another_users_run_on_the_same_channel_does_not_complete_this_users_first_sync(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    first = await follow(sessions, await add_user(sessions, "first"))
    second = await follow(sessions, await add_user(sessions, "second"))
    second_run = await only_run(sessions, second.id)

    await run_discovery(sessions, job_settings, second_run.job_id, FakeSource(INSIDE))

    untouched = await load(sessions, Subscription, first.id)
    assert untouched.initial_sync_completed_at is None
    assert untouched.last_successful_discovery_at is None
    assert (await only_run(sessions, first.id)).status == SyncStatus.PENDING


async def expire_and_reclaim(sessions: Sessions, settings: JobSettings, job_id: uuid.UUID) -> None:
    """What the dispatcher does once a worker stopped beating: the job waits again, due now."""
    async with sessions.begin() as session:
        await session.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id)
            .values(lease_expires_at=func.now() - timedelta(minutes=1))
        )
        assert await reclaim_expired_leases(session, settings) == 1
        await session.execute(
            update(ProcessingJob).where(ProcessingJob.id == job_id).values(available_at=func.now())
        )


async def test_c7_a_worker_that_lost_its_job_mid_run_saves_nothing_and_the_new_holder_completes_it(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    subscription = await follow(sessions, await add_user(sessions, "first"))
    run = await only_run_in_spec_window(sessions, subscription.id)
    source = FakeSource(INSIDE)
    new_holder: list[Lease] = []

    async def take_the_job_over() -> None:
        # While the first worker waits on YouTube its lease expires and another worker claims the job.
        await expire_and_reclaim(sessions, job_settings, run.job_id)
        async with sessions.begin() as session:
            lease = await claim_job(session, run.job_id, job_settings)
        assert lease is not None
        new_holder.append(lease)

    source.before_answering = take_the_job_over
    await run_discovery(sessions, job_settings, run.job_id, source)

    assert await count(sessions, select(Video).subquery()) == 0
    assert (await load(sessions, SyncRun, run.id)).status == SyncStatus.PENDING

    source.before_answering = None
    save = await run_sync(sessions, job_settings, [source], new_holder[0])
    assert save is not None
    async with sessions.begin() as session:
        await complete_job(session, new_holder[0])
        await save(session)

    assert (await load(sessions, SyncRun, run.id)).status == SyncStatus.SUCCEEDED
    assert await count(sessions, processing_jobs()) == 1


async def test_c7_a_worker_that_died_after_discovering_saved_nothing_and_the_retry_covers_the_same_window(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    subscription = await follow(sessions, await add_user(sessions, "first"))
    run = await only_run_in_spec_window(sessions, subscription.id)
    source = FakeSource(INSIDE)
    async with sessions.begin() as session:
        first_attempt = await claim_job(session, run.job_id, job_settings)
    assert first_attempt is not None
    assert await run_sync(sessions, job_settings, [source], first_attempt) is not None
    # The worker dies here, before it could save: nothing of the run is written.
    assert await count(sessions, select(Video).subquery()) == 0
    await expire_and_reclaim(sessions, job_settings, run.job_id)

    await run_discovery(sessions, job_settings, run.job_id, source)

    finished = await load(sessions, SyncRun, run.id)
    assert (finished.status, finished.window_start, finished.window_end) == (
        SyncStatus.SUCCEEDED,
        run.window_start,
        run.window_end,
    )
    assert (await load(sessions, ProcessingJob, run.job_id)).attempts == 2
    assert await count(sessions, processing_jobs()) == 1


async def test_c7_a_duplicate_message_after_success_does_nothing(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    subscription = await follow(sessions, await add_user(sessions, "first"))
    run = await only_run_in_spec_window(sessions, subscription.id)
    source = FakeSource(INSIDE)
    async with sessions.begin() as session:
        lease = await claim_job(session, run.job_id, job_settings)
    assert lease is not None
    # Already claimed, so this delivery does nothing.
    await run_discovery(sessions, job_settings, run.job_id, source)
    save = await run_sync(sessions, job_settings, [source], lease)
    assert save is not None
    async with sessions.begin() as session:
        await complete_job(session, lease)
        await save(session)

    # Finished, so neither a new delivery nor the spent lease does anything.
    await run_discovery(sessions, job_settings, run.job_id, source)
    assert await run_sync(sessions, job_settings, [source], lease) is None

    assert source.asked == 1
    assert await count(sessions, processing_jobs()) == 1


async def test_c8_a_failing_source_retries_and_the_last_attempt_records_the_failure(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    subscription = await follow(sessions, await add_user(sessions, "first"))
    run = await only_run(sessions, subscription.id)
    source = FakeSource([], failure=SourceUnavailable("the feed answered HTTP 500"))

    await run_discovery(sessions, job_settings, run.job_id, source)

    assert (await load(sessions, ProcessingJob, run.job_id)).status == JobStatus.RETRY_WAIT
    assert (await load(sessions, SyncRun, run.id)).status == SyncStatus.PENDING

    for _ in range(job_settings.job_max_attempts - 1):
        await make_due(sessions, run.job_id)
        await run_discovery(sessions, job_settings, run.job_id, source)

    assert source.asked == job_settings.job_max_attempts
    assert (await load(sessions, ProcessingJob, run.job_id)).status == JobStatus.FAILED
    failed = await load(sessions, SyncRun, run.id)
    assert (failed.status, failed.last_error) == (
        SyncStatus.FAILED,
        "FakeSource: the feed answered HTTP 500",
    )
    unmarked = await load(sessions, Subscription, subscription.id)
    assert unmarked.initial_sync_completed_at is None
    assert unmarked.last_successful_discovery_at is None  # the watermark never moves on failure


async def test_c9_saying_enabled_again_queues_nothing_but_pausing_and_resuming_retries_a_failed_sync(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    user_id = await add_user(sessions, "first")
    subscription = await follow(sessions, user_id)
    run = await only_run(sessions, subscription.id)
    await make_due(sessions, run.job_id, attempts=job_settings.job_max_attempts - 1)
    failing = FakeSource([], failure=SourceUnavailable("the feed answered HTTP 500"))
    await run_discovery(sessions, job_settings, run.job_id, failing)
    assert (await load(sessions, SyncRun, run.id)).status == SyncStatus.FAILED

    for _ in range(3):
        await set_enabled(sessions, user_id, subscription.id, True)
    assert len(await runs_of(sessions, subscription.id)) == 1

    await set_enabled(sessions, user_id, subscription.id, False)
    await set_enabled(sessions, user_id, subscription.id, True)
    assert [run.status for run in await runs_of(sessions, subscription.id)] == [
        SyncStatus.FAILED,
        SyncStatus.PENDING,
    ]


async def test_c8_any_failure_on_the_last_attempt_records_the_run_as_failed(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    subscription = await follow(sessions, await add_user(sessions, "first"))
    run = await only_run(sessions, subscription.id)
    await make_due(sessions, run.job_id, attempts=job_settings.job_max_attempts - 1)
    source = FakeSource([], failure=RuntimeError("an unexpected answer"))

    await run_discovery(sessions, job_settings, run.job_id, source)

    assert (await load(sessions, ProcessingJob, run.job_id)).status == JobStatus.FAILED
    failed = await load(sessions, SyncRun, run.id)
    assert (failed.status, failed.last_error) == (SyncStatus.FAILED, "an unexpected answer")


async def test_c8_a_window_with_more_uploads_than_a_source_lists_fails_at_once(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    subscription = await follow(sessions, await add_user(sessions, "first"))
    run = await only_run(sessions, subscription.id)
    source = FakeSource([], failure=TooManyUploads("more than 200 uploads in the videos tab"))

    await run_discovery(sessions, job_settings, run.job_id, source)

    job = await load(sessions, ProcessingJob, run.job_id)
    assert (job.status, job.attempts) == (JobStatus.FAILED, 1)  # not retried: it would recur
    failed = await load(sessions, SyncRun, run.id)
    assert (failed.status, failed.last_error) == (
        SyncStatus.FAILED,
        "more than 200 uploads in the videos tab",
    )


async def test_c9_a_run_for_a_paused_subscription_is_cancelled_and_resuming_starts_it_once_more(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    user_id = await add_user(sessions, "first")
    subscription = await follow(sessions, user_id)
    async with sessions() as session:
        await service.set_subscription_enabled(
            session, user_id, subscription.id, False, SINGAPORE, follows_per_hour=FOLLOWS_PER_HOUR
        )
    first_run = await only_run(sessions, subscription.id)
    source = FakeSource(INSIDE)

    await run_discovery(sessions, job_settings, first_run.job_id, source)

    assert source.asked == 0
    assert (await load(sessions, SyncRun, first_run.id)).status == SyncStatus.CANCELLED

    for _ in range(2):  # resuming twice queues one new run
        async with sessions() as session:
            await service.set_subscription_enabled(
                session,
                user_id,
                subscription.id,
                True,
                SINGAPORE,
                follows_per_hour=FOLLOWS_PER_HOUR,
            )
    runs = await runs_of(sessions, subscription.id)
    assert [run.status for run in runs] == [SyncStatus.CANCELLED, SyncStatus.PENDING]

    await run_discovery(sessions, job_settings, runs[1].job_id, source)

    assert (await load(sessions, Subscription, subscription.id)).initial_sync_completed_at
    async with sessions() as session:  # once done, pausing and resuming starts nothing new
        await service.set_subscription_enabled(
            session, user_id, subscription.id, False, SINGAPORE, follows_per_hour=FOLLOWS_PER_HOUR
        )
        await service.set_subscription_enabled(
            session, user_id, subscription.id, True, SINGAPORE, follows_per_hour=FOLLOWS_PER_HOUR
        )
    assert len(await runs_of(sessions, subscription.id)) == 2


async def test_c9_a_subscription_resumed_while_its_run_is_being_cancelled_keeps_the_run(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    user_id = await add_user(sessions, "first")
    subscription = await follow(sessions, user_id)
    await set_enabled(sessions, user_id, subscription.id, False)
    run = await only_run(sessions, subscription.id)
    source = FakeSource(INSIDE)

    async def resumed_after_the_check(lease: Lease) -> SaveResult | None:
        cancel = await run_sync(sessions, job_settings, [source], lease)
        # The worker read "paused"; the user resumes before it saves.
        await set_enabled(sessions, user_id, subscription.id, True)
        return cancel

    await run_job(sessions, job_settings, run.job_id, resumed_after_the_check)

    assert (await only_run(sessions, subscription.id)).status == SyncStatus.PENDING
    assert (await load(sessions, ProcessingJob, run.job_id)).status == JobStatus.RETRY_WAIT

    await make_due(sessions, run.job_id)
    await run_discovery(sessions, job_settings, run.job_id, source)

    assert (await only_run(sessions, subscription.id)).status == SyncStatus.SUCCEEDED
    assert (await load(sessions, Subscription, subscription.id)).initial_sync_completed_at


async def test_c9_a_run_whose_subscription_was_removed_is_cancelled(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    user_id = await add_user(sessions, "first")
    subscription = await follow(sessions, user_id)
    run = await only_run(sessions, subscription.id)
    async with sessions() as session:
        await service.remove_subscription(session, user_id, subscription.id)
    source = FakeSource(INSIDE)

    await run_discovery(sessions, job_settings, run.job_id, source)

    cancelled = await load(sessions, SyncRun, run.id)
    assert (cancelled.status, cancelled.subscription_id, cancelled.user_id) == (
        SyncStatus.CANCELLED,
        None,
        user_id,
    )
    assert source.asked == 0


async def test_c6_a_second_user_cannot_resume_or_restart_the_first_users_subscription(
    sessions: Sessions,
) -> None:
    first_user = await add_user(sessions, "first")
    second_user = await add_user(sessions, "second")
    subscription = await follow(sessions, first_user)

    with pytest.raises(service.SubscriptionNotFound):
        async with sessions() as session:
            await service.set_subscription_enabled(
                session,
                second_user,
                subscription.id,
                True,
                SINGAPORE,
                follows_per_hour=FOLLOWS_PER_HOUR,
            )

    assert len(await runs_of(sessions, subscription.id)) == 1
