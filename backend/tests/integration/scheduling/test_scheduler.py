"""WI-019 AC-05, C1, C3 to C5: the scheduler's tick, catch-up after downtime, coalescing and the watermark.

The tick runs in a transaction of the test's own; discovery jobs' work runs
directly, with a fake source at YouTube's edge. Times are relative to
PostgreSQL's clock, which the tick reads.
"""

import asyncio
import uuid
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update

from n2watch.accounts.tables import User, UserStatus
from n2watch.channels.tables import Subscription, SyncRun, SyncStatus, SyncTrigger
from n2watch.core.settings import JobSettings
from n2watch.discovery.sources import SourceUnavailable
from n2watch.discovery.windows import scheduled_window
from n2watch.jobs.tables import JobStage, JobStatus, OutboxEvent, ProcessingJob
from n2watch.scheduling.check_times import next_check
from n2watch.scheduling.tables import Schedule
from n2watch.scheduling.tick import run_tick
from n2watch.videos.tables import PublicationPrecision, TranscriptStatus, Video
from tests.integration.scheduling.support import (
    FakeSource,
    Sessions,
    add_channel,
    add_subscription,
    add_user,
    database_now,
    load,
    requests_of,
    run_discovery,
    runs_of,
    set_schedule,
    upload,
)

SINGAPORE = ZoneInfo("Asia/Singapore")
CHANNEL = "UCschedulerchannel00000a"
OTHER_CHANNEL = "UCschedulerchannel00000b"


async def tick(sessions: Sessions, settings: JobSettings) -> int | None:
    async with sessions.begin() as session:
        return await run_tick(session, settings)


async def a_user_due_now(
    sessions: Sessions, name: str, channel_id: uuid.UUID, watermark: datetime
) -> tuple[uuid.UUID, uuid.UUID]:
    """A user following the channel since `watermark`, whose schedule was due a minute ago."""
    user_id = await add_user(sessions, name)
    subscription_id = await add_subscription(sessions, user_id, channel_id, watermark)
    await set_schedule(sessions, user_id, await database_now(sessions) - timedelta(minutes=1))
    return user_id, subscription_id


async def discovery_jobs(sessions: Sessions) -> list[ProcessingJob]:
    async with sessions() as session:
        return list(
            await session.scalars(
                select(ProcessingJob).where(ProcessingJob.stage == JobStage.DISCOVERY)
            )
        )


async def schedule_of(sessions: Sessions, user_id: uuid.UUID) -> Schedule:
    async with sessions() as session:
        schedule = await session.scalar(select(Schedule).where(Schedule.user_id == user_id))
    assert schedule is not None
    return schedule


# C1: one tick at a time.


async def test_c1_a_scheduler_ticking_while_another_holds_the_lock_does_nothing(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id, _ = await a_user_due_now(sessions, "first", channel_id, now - timedelta(hours=4))

    async with sessions.begin() as first:
        assert await run_tick(first, job_settings) == 1
        # The first scheduler has not committed; a second ticks meanwhile.
        assert await tick(sessions, job_settings) is None

    assert len(await runs_of(sessions, user_id)) == 1
    assert len(await discovery_jobs(sessions)) == 1


async def test_c1_two_schedulers_ticking_at_once_write_one_set_of_runs(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id, _ = await a_user_due_now(sessions, "first", channel_id, now - timedelta(hours=4))

    outcomes = await asyncio.gather(tick(sessions, job_settings), tick(sessions, job_settings))

    # One ticked; the other held no lock, or found nothing due once the first had committed.
    assert sorted(outcomes, key=str) in ([0, 1], [1, None])
    assert len(await runs_of(sessions, user_id)) == 1
    assert len(await discovery_jobs(sessions)) == 1
    schedule = await schedule_of(sessions, user_id)
    assert schedule.next_run_at is not None and schedule.next_run_at > now


async def test_c1_a_tick_that_crashed_before_commit_wrote_nothing_and_the_next_tick_does_it(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id, _ = await a_user_due_now(sessions, "first", channel_id, now - timedelta(hours=4))
    due_at = (await schedule_of(sessions, user_id)).next_run_at

    async with sessions() as crashing, crashing.begin():
        assert await run_tick(crashing, job_settings) == 1
        await crashing.rollback()

    assert await runs_of(sessions, user_id) == []
    assert (await schedule_of(sessions, user_id)).next_run_at == due_at
    assert await tick(sessions, job_settings) == 1
    assert len(await runs_of(sessions, user_id)) == 1


# AC-05: catch-up after missed checks.


async def test_ac05_after_missed_checks_one_run_covers_the_gap_and_known_videos_are_not_queued_again(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    watermark = now - timedelta(days=5)
    user_id = await add_user(sessions, "first")
    subscription_id = await add_subscription(sessions, user_id, channel_id, watermark)
    # The scheduler was down for four days: a dozen checks were missed.
    await set_schedule(sessions, user_id, now - timedelta(days=4))
    already_processed = await add_processed_video(sessions, channel_id, now - timedelta(days=1))

    assert await tick(sessions, job_settings) == 1

    [run] = await runs_of(sessions, user_id)
    tick_start = run.started_at
    assert (run.window_start, run.window_end, run.window_shortened) == (
        watermark,
        tick_start,
        False,
    )
    [request] = await requests_of(sessions, user_id)
    assert request.trigger_type == SyncTrigger.SCHEDULED
    # One catch-up, then back to the listed times.
    next_run_at = (await schedule_of(sessions, user_id)).next_run_at
    assert next_run_at == next_check(
        [time(8), time(12), time(20)], None, job_settings.default_timezone, tick_start
    )

    missed = upload("missedupld1", now - timedelta(days=4, hours=12))  # before the 3-date lookback
    known = upload(already_processed, now - timedelta(days=1))
    await run_discovery(sessions, job_settings, run.job_id, FakeSource([missed, known]))

    finished = await load(sessions, SyncRun, run.id)
    assert (finished.status, finished.discovered_count) == (SyncStatus.SUCCEEDED, 2)
    queued = await process_video_jobs(sessions)
    assert sorted(queued) == sorted(["missedupld1", already_processed])
    assert queued.count(already_processed) == 1  # its finished job, not a new one
    subscription = await load(sessions, Subscription, subscription_id)
    assert subscription.last_successful_discovery_at == tick_start


async def test_ac05_a_check_due_while_the_catch_up_is_pending_starts_nothing(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id, _ = await a_user_due_now(sessions, "first", channel_id, now - timedelta(days=5))
    assert await tick(sessions, job_settings) == 1

    await set_schedule(sessions, user_id, now - timedelta(minutes=1))
    assert await tick(sessions, job_settings) == 1

    assert len(await runs_of(sessions, user_id)) == 1
    assert len(await requests_of(sessions, user_id)) == 1


async def test_ac05_a_run_whose_job_failed_does_not_block_the_next_check(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id, _ = await a_user_due_now(sessions, "first", channel_id, now - timedelta(days=1))
    assert await tick(sessions, job_settings) == 1
    [run] = await runs_of(sessions, user_id)
    # The worker was killed on the last attempt: the job failed, the run was never marked.
    async with sessions.begin() as session:
        await session.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == run.job_id)
            .values(status=JobStatus.FAILED, finished_at=func.now())
        )

    await set_schedule(sessions, user_id, now - timedelta(minutes=1))
    assert await tick(sessions, job_settings) == 1

    assert len(await runs_of(sessions, user_id)) == 2


# C3: who is checked.


async def test_c3_only_enabled_first_synced_subscriptions_of_active_users_with_due_schedules_are_checked(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    other_channel_id = await add_channel(sessions, OTHER_CHANNEL)
    now = await database_now(sessions)
    yesterday = now - timedelta(days=1)

    checked, _ = await a_user_due_now(sessions, "checked", channel_id, yesterday)
    await add_subscription(sessions, checked, other_channel_id, yesterday, enabled=False)
    not_synced_yet, _ = await a_user_due_now(sessions, "unsynced", channel_id, yesterday)
    async with sessions.begin() as session:
        await session.execute(
            update(Subscription)
            .where(Subscription.user_id == not_synced_yet)
            .values(last_successful_discovery_at=None, initial_sync_completed_at=None)
        )
    suspended, _ = await a_user_due_now(sessions, "suspended", channel_id, yesterday)
    await set_status(sessions, suspended, UserStatus.SUSPENDED)
    paused_schedule, _ = await a_user_due_now(sessions, "paused", channel_id, yesterday)
    await set_schedule(sessions, paused_schedule, None, enabled=False)
    not_due, _ = await a_user_due_now(sessions, "later", channel_id, yesterday)
    await set_schedule(sessions, not_due, now + timedelta(hours=1))

    assert await tick(sessions, job_settings) == 3  # checked, unsynced and suspended were due

    assert [run.channel_id for run in await runs_of(sessions, checked)] == [channel_id]
    for user_id in (not_synced_yet, suspended, paused_schedule, not_due):
        assert await runs_of(sessions, user_id) == []
        assert await requests_of(sessions, user_id) == []


async def test_c3_after_an_outage_longer_than_the_limit_the_window_is_shortened_and_marked(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id, _ = await a_user_due_now(sessions, "first", channel_id, now - timedelta(days=60))

    await tick(sessions, job_settings)

    [run] = await runs_of(sessions, user_id)
    assert run.window_shortened
    assert run.window_start == run.started_at - timedelta(days=job_settings.sync_max_days)


async def test_c3_a_user_who_follows_a_channel_gets_the_default_schedule_written_down_once(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    follower = await add_user(sessions, "follower")
    await add_subscription(sessions, follower, channel_id, now - timedelta(hours=1))
    nobody_followed = await add_user(sessions, "newcomer")

    assert await tick(sessions, job_settings) == 0
    assert await tick(sessions, job_settings) == 0

    schedule = await schedule_of(sessions, follower)
    assert (schedule.check_times, schedule.interval_minutes, schedule.enabled) == (
        [time(8), time(12), time(20)],
        None,
        True,
    )
    assert schedule.next_run_at is not None and now < schedule.next_run_at
    assert schedule.next_run_at <= now + timedelta(hours=12)
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(Schedule)) == 1
        assert (
            await session.scalar(select(Schedule.id).where(Schedule.user_id == nobody_followed))
            is None
        )


# C4: coalescing.


async def test_c4_users_due_together_on_one_channel_share_one_job_and_each_run_keeps_its_window(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    long_ago, recently = now - timedelta(days=6), now - timedelta(hours=2)
    first, first_subscription = await a_user_due_now(sessions, "first", channel_id, long_ago)
    second, second_subscription = await a_user_due_now(sessions, "second", channel_id, recently)

    await tick(sessions, job_settings)

    [first_run] = await runs_of(sessions, first)
    [second_run] = await runs_of(sessions, second)
    assert first_run.job_id == second_run.job_id
    assert len(await discovery_jobs(sessions)) == 1
    assert first_run.request_id != second_run.request_id  # each user's own request
    assert first_run.window_start == long_ago
    assert (second_run.window_start, second_run.window_end) == (
        scheduled_window(recently, second_run.started_at, SINGAPORE, job_settings.sync_max_days)[
            0
        ].start,
        second_run.started_at,
    )

    only_in_first_window = upload("olderupload", now - timedelta(days=5))
    in_both = upload("newerupload", now - timedelta(hours=1))
    source = FakeSource([only_in_first_window, in_both])
    await run_discovery(sessions, job_settings, first_run.job_id, source)

    assert source.asked == [long_ago]  # YouTube asked once, for the span of both windows
    first_done = await load(sessions, SyncRun, first_run.id)
    second_done = await load(sessions, SyncRun, second_run.id)
    assert (first_done.status, first_done.discovered_count) == (SyncStatus.SUCCEEDED, 2)
    assert (second_done.status, second_done.discovered_count) == (SyncStatus.SUCCEEDED, 1)
    for subscription_id in (first_subscription, second_subscription):
        subscription = await load(sessions, Subscription, subscription_id)
        assert subscription.last_successful_discovery_at == first_run.started_at


async def test_c4_a_subscription_paused_before_the_shared_job_runs_is_cancelled_alone(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    yesterday = now - timedelta(days=1)
    first, _ = await a_user_due_now(sessions, "first", channel_id, yesterday)
    second, second_subscription = await a_user_due_now(sessions, "second", channel_id, yesterday)
    await tick(sessions, job_settings)
    async with sessions.begin() as session:
        await session.execute(
            update(Subscription).where(Subscription.id == second_subscription).values(enabled=False)
        )
    [first_run] = await runs_of(sessions, first)

    await run_discovery(sessions, job_settings, first_run.job_id, FakeSource([]))

    assert (await load(sessions, SyncRun, first_run.id)).status == SyncStatus.SUCCEEDED
    [second_run] = await runs_of(sessions, second)
    assert second_run.status == SyncStatus.CANCELLED
    paused = await load(sessions, Subscription, second_subscription)
    assert paused.last_successful_discovery_at == yesterday


# C5: the watermark moves only on success.


async def test_c5_a_failed_scheduled_run_leaves_the_watermark_where_it_was(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    watermark = now - timedelta(days=2)
    user_id, subscription_id = await a_user_due_now(sessions, "first", channel_id, watermark)
    await tick(sessions, job_settings)
    [run] = await runs_of(sessions, user_id)
    async with sessions.begin() as session:
        await session.execute(
            update(ProcessingJob).where(ProcessingJob.id == run.job_id).values(attempts=2)
        )

    await run_discovery(
        sessions, job_settings, run.job_id, FakeSource([], SourceUnavailable("feed: timed out"))
    )

    failed = await load(sessions, SyncRun, run.id)
    assert failed.status == SyncStatus.FAILED
    assert failed.last_error is not None and "feed: timed out" in failed.last_error
    subscription = await load(sessions, Subscription, subscription_id)
    assert subscription.last_successful_discovery_at == watermark


async def test_c5_the_watermark_is_never_moved_back(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id, subscription_id = await a_user_due_now(
        sessions, "first", channel_id, now - timedelta(days=1)
    )
    await tick(sessions, job_settings)
    [run] = await runs_of(sessions, user_id)
    later = now + timedelta(hours=1)  # a later run finished first
    async with sessions.begin() as session:
        await session.execute(
            update(Subscription)
            .where(Subscription.id == subscription_id)
            .values(last_successful_discovery_at=later)
        )

    await run_discovery(sessions, job_settings, run.job_id, FakeSource([]))

    assert (await load(sessions, Subscription, subscription_id)).last_successful_discovery_at == (
        later
    )


async def set_status(sessions: Sessions, user_id: uuid.UUID, status: UserStatus) -> None:
    async with sessions.begin() as session:
        await session.execute(update(User).where(User.id == user_id).values(status=status))


async def add_processed_video(
    sessions: Sessions, channel_id: uuid.UUID, published_at: datetime
) -> str:
    """A video already discovered and processed: its `process_video` job succeeded."""
    youtube_video_id = "knownvideo1"
    async with sessions.begin() as session:
        video = Video(
            youtube_video_id=youtube_video_id,
            channel_id=channel_id,
            title="Known",
            youtube_url=f"https://www.youtube.com/watch?v={youtube_video_id}",
            published_at=published_at,
            publication_date=published_at.astimezone(UTC).date(),
            publication_precision=PublicationPrecision.EXACT,
            transcript_status=TranscriptStatus.PENDING,
            transcript_truncated=False,
        )
        session.add(video)
        await session.flush()
        job = ProcessingJob(
            job_key=f"process_video:{video.id}",
            stage=JobStage.PROCESS_VIDEO,
            status=JobStatus.SUCCEEDED,
            video_id=video.id,
        )
        session.add(job)
        await session.flush()
        session.add(OutboxEvent(job_id=job.id, published_at=func.now()))
    return youtube_video_id


async def process_video_jobs(sessions: Sessions) -> list[str]:
    """The YouTube IDs of the videos that have a `process_video` job, one entry per job."""
    async with sessions() as session:
        return list(
            await session.scalars(
                select(Video.youtube_video_id)
                .join(ProcessingJob, ProcessingJob.video_id == Video.id)
                .where(ProcessingJob.stage == JobStage.PROCESS_VIDEO)
            )
        )
