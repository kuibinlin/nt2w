"""WI-019 AC-05, C1, C3 to C5 and C10, and WI-021's time zones: the scheduler's tick, catch-up after
downtime, coalescing, the watermark and the default schedule.

The tick runs in a transaction of the test's own; discovery jobs' work runs
directly, with a fake source at YouTube's edge. Times are relative to
PostgreSQL's clock, which the tick reads.
"""

import asyncio
import uuid
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update

from nt2w.accounts.tables import User, UserStatus
from nt2w.channels.tables import Subscription, SyncRun, SyncStatus, SyncTrigger
from nt2w.core.settings import JobSettings
from nt2w.discovery.sources import SourceUnavailable, TooManyUploads, UploadList
from nt2w.discovery.windows import initial_sync_window, scheduled_window
from nt2w.jobs.tables import JobStage, JobStatus, OutboxEvent, ProcessingJob
from nt2w.scheduling.check_times import next_check
from nt2w.scheduling.schedules import get_schedule, save_schedule
from nt2w.scheduling.tables import Schedule
from nt2w.scheduling.tick import run_tick
from nt2w.videos.tables import PublicationPrecision, TranscriptStatus, Video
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


async def test_c3_only_enabled_subscriptions_of_active_users_with_due_schedules_are_checked(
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
    # Paused, though its next check is past: the pause alone keeps it from running.
    await set_schedule(sessions, paused_schedule, now - timedelta(minutes=1), enabled=False)
    not_due, _ = await a_user_due_now(sessions, "later", channel_id, yesterday)
    await set_schedule(sessions, not_due, now + timedelta(hours=1))

    assert await tick(sessions, job_settings) == 3  # checked, unsynced and suspended were due

    assert [run.channel_id for run in await runs_of(sessions, checked)] == [channel_id]
    # A subscription with no first sync done has its first sync started again.
    [first_sync] = await requests_of(sessions, not_synced_yet)
    assert first_sync.trigger_type == SyncTrigger.INITIAL
    for user_id in (suspended, paused_schedule, not_due):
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


async def test_c4_users_due_together_on_one_channel_share_one_job_and_each_marks_its_own_watermark(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    first, first_subscription = await a_user_due_now(
        sessions, "first", channel_id, now - timedelta(hours=2)
    )
    second, second_subscription = await a_user_due_now(
        sessions, "second", channel_id, now - timedelta(hours=7)
    )

    await tick(sessions, job_settings)

    [first_run] = await runs_of(sessions, first)
    [second_run] = await runs_of(sessions, second)
    assert first_run.job_id == second_run.job_id
    assert len(await discovery_jobs(sessions)) == 1
    assert first_run.request_id != second_run.request_id  # each user's own request
    lookback = scheduled_window(now, first_run.started_at, SINGAPORE, job_settings.sync_max_days)[0]
    for run in (first_run, second_run):
        assert (run.window_start, run.window_end) == (lookback.start, run.started_at)

    source = FakeSource([upload("newupload01", now - timedelta(hours=1))])
    await run_discovery(sessions, job_settings, first_run.job_id, source)

    assert len(source.asked) == 1  # YouTube asked once for both users
    for run_id in (first_run.id, second_run.id):
        done = await load(sessions, SyncRun, run_id)
        assert (done.status, done.discovered_count) == (SyncStatus.SUCCEEDED, 1)
    for subscription_id in (first_subscription, second_subscription):
        subscription = await load(sessions, Subscription, subscription_id)
        assert subscription.last_successful_discovery_at == first_run.started_at


async def test_c4_a_catch_up_has_a_job_of_its_own_and_its_failure_fails_no_one_else(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    long_ago = now - timedelta(days=job_settings.sync_max_days)
    on_time, on_time_subscription = await a_user_due_now(
        sessions, "ontime", channel_id, now - timedelta(hours=2)
    )
    returning, returning_subscription = await a_user_due_now(
        sessions, "returning", channel_id, long_ago
    )

    await tick(sessions, job_settings)

    [on_time_run] = await runs_of(sessions, on_time)
    [catch_up_run] = await runs_of(sessions, returning)
    assert on_time_run.job_id != catch_up_run.job_id
    assert len(await discovery_jobs(sessions)) == 2
    async with sessions.begin() as session:
        await session.execute(
            update(ProcessingJob).where(ProcessingJob.id == catch_up_run.job_id).values(attempts=2)
        )
    await run_discovery(
        sessions,
        job_settings,
        catch_up_run.job_id,
        FakeSource([], SourceUnavailable("yt-dlp: too many uploads")),
    )
    await run_discovery(sessions, job_settings, on_time_run.job_id, FakeSource([]))

    assert (await load(sessions, SyncRun, catch_up_run.id)).status == SyncStatus.FAILED
    assert (await load(sessions, SyncRun, on_time_run.id)).status == SyncStatus.SUCCEEDED
    returning_after = await load(sessions, Subscription, returning_subscription)
    assert returning_after.last_successful_discovery_at == long_ago
    on_time_after = await load(sessions, Subscription, on_time_subscription)
    assert on_time_after.last_successful_discovery_at == on_time_run.started_at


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


async def test_c3_a_first_sync_that_failed_is_started_again_once_at_the_next_check(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id, subscription_id = await a_user_due_now(sessions, "first", channel_id, now)
    async with sessions.begin() as session:
        await session.execute(
            update(Subscription)
            .where(Subscription.id == subscription_id)
            .values(last_successful_discovery_at=None, initial_sync_completed_at=None)
        )

    await tick(sessions, job_settings)
    await set_schedule(sessions, user_id, await database_now(sessions) - timedelta(minutes=1))
    await tick(sessions, job_settings)  # due again while the restarted first sync waits

    [request] = await requests_of(sessions, user_id)
    assert request.trigger_type == SyncTrigger.INITIAL
    [run] = await runs_of(sessions, user_id)
    await run_discovery(sessions, job_settings, run.job_id, FakeSource([]))
    synced = await load(sessions, Subscription, subscription_id)
    assert synced.initial_sync_completed_at is not None
    assert synced.last_successful_discovery_at == run.window_end


# C3: a catch-up too long to list.


class ListsOnlyRecentUploads:
    """A channel so busy that a source refuses to list more than the last few days of it."""

    def __init__(self, listable_since: datetime) -> None:
        self.listable_since = listable_since
        self.asked: list[datetime] = []

    async def uploads_since(self, youtube_channel_id: str, since: datetime) -> UploadList:
        self.asked.append(since)
        if since < self.listable_since:
            raise TooManyUploads(f"more than 200 uploads since {since}")
        return UploadList([upload("recentvideo", self.listable_since)], complete=True)


async def test_c3_a_catch_up_too_long_to_list_checks_the_usual_dates_and_says_it_was_shortened(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id, subscription_id = await a_user_due_now(
        sessions, "first", channel_id, now - timedelta(days=20)
    )
    await tick(sessions, job_settings)
    [run] = await runs_of(sessions, user_id)
    lookback = scheduled_window(
        run.started_at, run.started_at, SINGAPORE, job_settings.sync_max_days
    )[0]
    source = ListsOnlyRecentUploads(listable_since=lookback.start)

    await run_discovery(sessions, job_settings, run.job_id, source)

    assert source.asked == [run.window_start, lookback.start]
    done = await load(sessions, SyncRun, run.id)
    assert (done.status, done.discovered_count) == (SyncStatus.SUCCEEDED, 1)
    assert (done.window_start, done.window_shortened) == (lookback.start, True)
    subscription = await load(sessions, Subscription, subscription_id)
    assert subscription.last_successful_discovery_at == run.window_end


class PausedWhileAsked(FakeSource):
    """YouTube does not answer, and meanwhile the user pauses the subscription."""

    def __init__(self, sessions: Sessions, subscription_id: uuid.UUID) -> None:
        super().__init__([], SourceUnavailable("feed: timed out"))
        self.sessions = sessions
        self.subscription_id = subscription_id

    async def uploads_since(self, youtube_channel_id: str, since: datetime) -> UploadList:
        async with self.sessions.begin() as session:
            await session.execute(
                update(Subscription)
                .where(Subscription.id == self.subscription_id)
                .values(enabled=False)
            )
        return await super().uploads_since(youtube_channel_id, since)


async def test_c5_a_run_paused_before_its_job_failed_for_good_is_cancelled_not_failed(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id, subscription_id = await a_user_due_now(
        sessions, "first", channel_id, now - timedelta(days=1)
    )
    await tick(sessions, job_settings)
    [run] = await runs_of(sessions, user_id)
    async with sessions.begin() as session:
        await session.execute(
            update(ProcessingJob).where(ProcessingJob.id == run.job_id).values(attempts=2)
        )
    await run_discovery(
        sessions, job_settings, run.job_id, PausedWhileAsked(sessions, subscription_id)
    )

    assert (await load(sessions, SyncRun, run.id)).status == SyncStatus.CANCELLED


# C10: the default schedule, and how soon a saved one may check.


async def test_c10_a_default_the_scheduler_wrote_down_stays_the_default_and_follows_the_operator(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id = await add_user(sessions, "follower")
    await add_subscription(sessions, user_id, channel_id, now - timedelta(hours=1))
    await tick(sessions, job_settings)
    assert (await schedule_of(sessions, user_id)).is_default

    async with sessions() as session:
        shown = await get_schedule(session, job_settings, user_id, SINGAPORE)
    assert (shown.is_default, shown.check_times) == (True, [time(8), time(12), time(20)])

    changed = job_settings.model_copy(update={"schedule_default_times": [time(9, 30)]})
    async with sessions() as session:
        shown = await get_schedule(session, changed, user_id, SINGAPORE)
    assert (shown.is_default, shown.check_times) == (True, [time(9, 30)])
    async with sessions.begin() as session:
        await session.execute(
            update(Schedule)
            .where(Schedule.user_id == user_id)
            .values(next_run_at=now - timedelta(minutes=1))
        )
    await tick(sessions, changed)
    written = await schedule_of(sessions, user_id)
    assert written.check_times == [time(9, 30)]
    assert written.next_run_at is not None
    assert written.next_run_at.astimezone(SINGAPORE).time() == time(9, 30)


async def test_c10_saving_again_and_again_does_not_check_sooner_than_the_minimum_after_the_last_check(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id, _ = await a_user_due_now(sessions, "first", channel_id, now - timedelta(hours=1))
    await tick(sessions, job_settings)
    [last_check] = await requests_of(sessions, user_id)
    soon = (
        (now + timedelta(minutes=2)).astimezone(SINGAPORE).time().replace(second=0, microsecond=0)
    )

    async with sessions() as session:
        saved = await save_schedule(
            session, job_settings, user_id, SINGAPORE, [soon], interval_minutes=None, enabled=True
        )

    assert saved.next_run_at is not None
    minimum = timedelta(minutes=job_settings.schedule_min_interval_minutes)
    assert saved.next_run_at >= last_check.created_at + minimum
    # The next listed time after the minimum: the same time tomorrow.
    assert saved.next_run_at - now > timedelta(hours=23)


# WI-021 C5: each user's checks are in their own time zone.

LOS_ANGELES = ZoneInfo("America/Los_Angeles")


async def test_wi021_c5_a_default_schedule_is_written_at_the_users_own_local_times(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    in_singapore = await add_user(sessions, "singapore")
    in_los_angeles = await add_user(sessions, "los-angeles", timezone="America/Los_Angeles")
    for user_id in (in_singapore, in_los_angeles):
        await add_subscription(sessions, user_id, channel_id, now - timedelta(hours=1))

    await tick(sessions, job_settings)

    for user_id, zone in ((in_singapore, SINGAPORE), (in_los_angeles, LOS_ANGELES)):
        schedule = await schedule_of(sessions, user_id)
        assert schedule.next_run_at == next_check(schedule.check_times, None, zone, now)
        assert schedule.next_run_at.astimezone(zone).time() in schedule.check_times


async def test_wi021_c5_a_due_check_looks_back_over_the_users_own_dates_and_moves_to_their_next_time(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    in_singapore, _ = await a_user_due_now(sessions, "singapore", channel_id, now)
    in_los_angeles = await add_user(sessions, "los-angeles", timezone="America/Los_Angeles")
    await add_subscription(sessions, in_los_angeles, channel_id, now)
    await set_schedule(sessions, in_los_angeles, now - timedelta(minutes=1))

    await tick(sessions, job_settings)

    [singapore_run] = await runs_of(sessions, in_singapore)
    [los_angeles_run] = await runs_of(sessions, in_los_angeles)
    for run, zone in ((singapore_run, SINGAPORE), (los_angeles_run, LOS_ANGELES)):
        lookback = scheduled_window(now, run.started_at, zone, job_settings.sync_max_days)[0]
        assert run.window_start == lookback.start
        assert run.window_start.astimezone(zone).time() == time(0)
        schedule = await schedule_of(sessions, run.user_id)
        assert schedule.next_run_at is not None
        assert schedule.next_run_at.astimezone(zone).time() in schedule.check_times
    # Local midnights 16 hours apart (15 in summer): different windows, so different jobs.
    assert singapore_run.job_id != los_angeles_run.job_id


async def test_wi021_c5_a_catch_up_too_long_to_list_falls_back_to_the_users_own_dates(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id = await add_user(sessions, "los-angeles", timezone="America/Los_Angeles")
    await add_subscription(sessions, user_id, channel_id, now - timedelta(days=20))
    await set_schedule(sessions, user_id, now - timedelta(minutes=1))
    await tick(sessions, job_settings)
    [run] = await runs_of(sessions, user_id)
    lookback = scheduled_window(
        run.started_at, run.started_at, LOS_ANGELES, job_settings.sync_max_days
    )[0]
    source = ListsOnlyRecentUploads(listable_since=lookback.start)

    await run_discovery(sessions, job_settings, run.job_id, source)

    assert source.asked == [run.window_start, lookback.start]
    done = await load(sessions, SyncRun, run.id)
    assert (done.status, done.window_start, done.window_shortened) == (
        SyncStatus.SUCCEEDED,
        lookback.start,
        True,
    )


async def test_wi021_c5_catch_ups_from_one_watermark_share_a_job_only_with_the_same_local_dates(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    watermark = now - timedelta(days=20)  # left by one shared check, before an outage
    users = {
        "singapore": SINGAPORE,
        "kuala-lumpur": ZoneInfo("Asia/Kuala_Lumpur"),  # the same local midnight
        "los-angeles": LOS_ANGELES,
    }
    user_ids = {}
    for name, zone in users.items():
        user_ids[name] = await add_user(sessions, name, timezone=zone.key)
        await add_subscription(sessions, user_ids[name], channel_id, watermark)
        await set_schedule(sessions, user_ids[name], now - timedelta(minutes=1))

    await tick(sessions, job_settings)

    runs = {name: (await runs_of(sessions, user_id))[0] for name, user_id in user_ids.items()}
    assert runs["singapore"].job_id == runs["kuala-lumpur"].job_id
    assert runs["singapore"].job_id != runs["los-angeles"].job_id
    # Too long to list: each job falls back to its own users' three local dates.
    source = ListsOnlyRecentUploads(listable_since=now - timedelta(days=4))
    for job_id in {run.job_id for run in runs.values()}:
        await run_discovery(sessions, job_settings, job_id, source)
    tick_start = runs["singapore"].started_at
    for name, run in runs.items():
        done = await load(sessions, SyncRun, run.id)
        lookback, _ = scheduled_window(
            tick_start, tick_start, users[name], job_settings.sync_max_days
        )
        assert (done.status, done.window_start, done.window_shortened) == (
            SyncStatus.SUCCEEDED,
            lookback.start,
            True,
        ), name


async def test_wi021_a_stored_zone_that_no_longer_loads_does_not_stop_the_scheduler(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    gone = await add_user(sessions, "gone", timezone="Gone/Nowhere")
    await add_subscription(sessions, gone, channel_id, now - timedelta(hours=1))
    await set_schedule(sessions, gone, now - timedelta(minutes=2))
    other, _ = await a_user_due_now(sessions, "other", channel_id, now - timedelta(hours=1))

    assert await tick(sessions, job_settings) == 2

    # Read in the operator's default zone, like a user who never chose one.
    for user_id in (gone, other):
        [run] = await runs_of(sessions, user_id)
        assert run.window_start.astimezone(SINGAPORE).time() == time(0)


async def test_wi021_c4_a_failed_first_sync_restarted_by_the_tick_covers_the_users_own_dates(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    channel_id = await add_channel(sessions, CHANNEL)
    now = await database_now(sessions)
    user_id = await add_user(sessions, "los-angeles", timezone="America/Los_Angeles")
    await add_subscription(sessions, user_id, channel_id, None)
    await set_schedule(sessions, user_id, now - timedelta(minutes=1))

    await tick(sessions, job_settings)

    [run] = await runs_of(sessions, user_id)
    assert run.window_start == initial_sync_window(run.started_at, LOS_ANGELES).start
