"""WI-026 C9 and C16: each alert condition fires past its threshold and not before it (spec §17.8, ADR-0021)."""

from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, insert

from nt2w.accounts.tables import UserRole, UserStatus
from nt2w.backups.tables import BackupRun
from nt2w.core.settings import Settings
from nt2w.jobs.tables import JobStage, JobStatus
from nt2w.operations.conditions import (
    CONDITIONS,
    CheckContext,
    Condition,
    DiskUsage,
    Finding,
    accounts_waiting,
    backup,
    disk_free,
    queue_wait,
    scheduler_stale,
    stage_failures,
)
from nt2w.operations.heartbeats import SCHEDULER
from nt2w.operations.tables import Heartbeat
from tests.integration.notifications.support import Sessions
from tests.integration.operations.support import ERROR_TEXT_MARKER, add_account, add_job

GIB = 1024**3
HALF_FREE = DiskUsage(total_bytes=100 * GIB, free_bytes=50 * GIB)


def disk_with(free_percent: float) -> DiskUsage:
    return DiskUsage(total_bytes=100 * GIB, free_bytes=int(free_percent * GIB))


async def findings(
    sessions: Sessions,
    settings: Settings,
    condition: Condition,
    disk: DiskUsage = HALF_FREE,
) -> list[Finding]:
    def disk_usage(path: Path) -> DiskUsage:
        assert path == settings.alert_disk_path
        return disk

    async with sessions() as session:
        return await condition(CheckContext(session, settings, disk_usage))


async def beat(sessions: Sessions, ago: timedelta) -> None:
    async with sessions.begin() as session:
        await session.execute(insert(Heartbeat).values(service=SCHEDULER, beat_at=func.now() - ago))


async def add_backup(sessions: Sessions, *, hours_ago: float, succeeded: bool) -> None:
    finished = func.now() - timedelta(hours=hours_ago)
    outcome = (
        {"file_name": "nt2w-example.dump", "size_bytes": 1024}
        if succeeded
        else {"failure": "pg_dump failed; see the backup service's log"}
    )
    async with sessions.begin() as session:
        await session.execute(
            insert(BackupRun).values(
                started_at=finished - timedelta(minutes=5),
                finished_at=finished,
                succeeded=succeeded,
                **outcome,
            )
        )


def test_c9_every_condition_is_registered_once_under_its_permanent_name() -> None:
    assert dict(CONDITIONS) == {
        "disk_free": disk_free,
        "scheduler_stale": scheduler_stale,
        "queue_wait": queue_wait,
        "stage_failures": stage_failures,
        "backup": backup,
        "accounts_waiting": accounts_waiting,
    }


async def test_c16_a_recent_backup_that_worked_raises_nothing(
    sessions: Sessions, settings: Settings
) -> None:
    await add_account(sessions, "admin", UserRole.ADMIN, created_hours_ago=1000)
    await add_backup(sessions, hours_ago=48, succeeded=False)
    await add_backup(sessions, hours_ago=settings.alert_backup_max_age_hours - 1, succeeded=True)

    assert await findings(sessions, settings, backup) == []


async def test_c16_a_latest_backup_that_failed_fires_with_its_reason(
    sessions: Sessions, settings: Settings
) -> None:
    await add_backup(sessions, hours_ago=3, succeeded=True)
    await add_backup(sessions, hours_ago=1, succeeded=False)

    [failed] = await findings(sessions, settings, backup)

    assert failed.subject == ""
    assert failed.message == (
        "The latest backup failed 1 hour ago: pg_dump failed; see the backup service's log."
    )


async def test_c16_a_last_success_older_than_the_threshold_fires_though_nothing_failed(
    sessions: Sessions, settings: Settings
) -> None:
    """A backup that cannot reach the database records nothing: only the age shows it."""
    max_age = settings.alert_backup_max_age_hours
    await add_backup(sessions, hours_ago=max_age + 1, succeeded=True)

    [stale] = await findings(sessions, settings, backup)

    assert stale.message.startswith(
        f"The last backup that worked finished {max_age + 1} hours ago; "
        f"the alert is at {max_age} hours."
    )


async def test_c16_with_no_backup_ever_it_fires_only_once_the_installation_is_older_than_the_threshold(
    sessions: Sessions, settings: Settings
) -> None:
    max_age = settings.alert_backup_max_age_hours
    assert await findings(sessions, settings, backup) == []  # no account yet

    await add_account(sessions, "admin", UserRole.ADMIN, created_hours_ago=max_age - 1)
    assert await findings(sessions, settings, backup) == []

    await add_account(sessions, "earlier", UserRole.ADMIN, created_hours_ago=max_age + 2)
    [never] = await findings(sessions, settings, backup)
    assert never.message.startswith(
        f"No backup has worked yet, {max_age + 2} hours after the first account was made"
    )


async def test_c9_disk_free_fires_below_its_threshold(
    sessions: Sessions, settings: Settings
) -> None:
    settings = settings.model_copy(
        update={"alert_disk_path": Path("/data"), "alert_disk_free_percent": 10}
    )

    assert await findings(sessions, settings, disk_free, disk_with(10)) == []
    [finding] = await findings(sessions, settings, disk_free, disk_with(9.5))

    assert finding.subject == "/data"
    assert "9.5% free" in finding.message and "10%" in finding.message


async def test_c9_a_scheduler_never_seen_or_silent_too_long_is_stale(
    sessions: Sessions, settings: Settings
) -> None:
    [never] = await findings(sessions, settings, scheduler_stale)
    assert "never" in never.message

    await beat(sessions, timedelta(minutes=settings.alert_scheduler_stale_minutes - 1))
    assert await findings(sessions, settings, scheduler_stale) == []


async def test_c9_a_scheduler_silent_past_the_threshold_is_stale(
    sessions: Sessions, settings: Settings
) -> None:
    await beat(sessions, timedelta(minutes=settings.alert_scheduler_stale_minutes + 1))

    [stale] = await findings(sessions, settings, scheduler_stale)

    assert stale.subject == ""
    assert f"{settings.alert_scheduler_stale_minutes + 1} minutes ago" in stale.message


async def test_c9_a_stage_whose_oldest_due_job_waited_too_long_with_none_started_fires_for_that_stage_only(
    sessions: Sessions, settings: Settings
) -> None:
    threshold = timedelta(minutes=settings.alert_queue_wait_minutes)
    await add_job(sessions, JobStage.PROCESS_VIDEO, JobStatus.QUEUED, ago=threshold * 2)
    await add_job(sessions, JobStage.PROCESS_VIDEO, JobStatus.QUEUED, ago=timedelta(minutes=1))
    # Not stalled: due recently; waiting for its retry time.
    await add_job(sessions, JobStage.SUMMARISE_VIDEO, JobStatus.QUEUED, ago=threshold / 2)
    await add_job(sessions, JobStage.DELIVERY, JobStatus.RETRY_WAIT, ago=threshold * 2)

    [stalled] = await findings(sessions, settings, queue_wait)

    assert stalled.subject == JobStage.PROCESS_VIDEO
    assert stalled.message.startswith(
        f"Download and transcription: 2 due jobs waiting, the oldest for "
        f"{settings.alert_queue_wait_minutes * 2} minutes, and none started in the last "
        f"{settings.alert_queue_wait_minutes} minutes."
    )


async def test_c9_a_stage_working_through_a_backlog_is_not_stalled(
    sessions: Sessions, settings: Settings
) -> None:
    """A worker running a job, or one that started a job within the threshold, is busy, not stuck."""
    threshold = timedelta(minutes=settings.alert_queue_wait_minutes)
    for stage in (JobStage.PROCESS_VIDEO, JobStage.SUMMARISE_VIDEO):
        await add_job(sessions, stage, JobStatus.QUEUED, ago=threshold * 2)
    # Running since long before the threshold: a long transcription.
    await add_job(sessions, JobStage.PROCESS_VIDEO, JobStatus.RUNNING, ago=threshold * 2)
    # Started a minute ago, failed, and now waits to retry.
    await add_job(
        sessions, JobStage.SUMMARISE_VIDEO, JobStatus.RETRY_WAIT, ago=timedelta(minutes=1)
    )

    assert await findings(sessions, settings, queue_wait) == []


async def test_c9_a_stage_failing_repeatedly_within_the_window_fires_and_names_the_commonest_error_class(
    sessions: Sessions, settings: Settings
) -> None:
    settings = settings.model_copy(update={"alert_failures": 3, "alert_failure_window_minutes": 60})
    inside = timedelta(minutes=30)
    outside = timedelta(minutes=90)
    stage = JobStage.SUMMARISE_VIDEO
    await add_job(sessions, stage, JobStatus.FAILED, ago=inside, error_class="ModelGone")
    await add_job(sessions, stage, JobStatus.RETRY_WAIT, ago=inside, error_class="ModelGone")
    # Not counted: failed before the window; postponed, which is waiting; succeeded.
    await add_job(sessions, stage, JobStatus.FAILED, ago=outside, error_class="ModelGone")
    await add_job(sessions, stage, JobStatus.RETRY_WAIT, ago=inside, error_class="JobPostponed")
    await add_job(sessions, stage, JobStatus.SUCCEEDED, ago=inside)
    assert await findings(sessions, settings, stage_failures) == []

    await add_job(sessions, stage, JobStatus.FAILED, ago=inside, error_class="Timeout")

    [failing] = await findings(sessions, settings, stage_failures)
    assert failing.subject == stage
    assert failing.message.startswith("Summary: 3 jobs failed in the last 60 minutes")
    assert "most often with ModelGone" in failing.message
    assert ERROR_TEXT_MARKER not in failing.message


async def test_accounts_waiting_fires_while_a_request_waits_and_says_how_many_never_who(
    sessions: Sessions, settings: Settings
) -> None:
    await add_account(sessions, "admin", UserRole.ADMIN)
    await add_account(sessions, "away", status=UserStatus.SUSPENDED)
    await add_account(sessions, "turned-down", status=UserStatus.REJECTED)
    assert await findings(sessions, settings, accounts_waiting) == []

    await add_account(sessions, "asker", status=UserStatus.PENDING)
    assert await findings(sessions, settings, accounts_waiting) == [
        Finding("", "1 account request is waiting for an administrator's approval.")
    ]

    await add_account(sessions, "second-asker", status=UserStatus.PENDING)
    [waiting] = await findings(sessions, settings, accounts_waiting)
    assert waiting.message == "2 account requests are waiting for an administrator's approval."
    assert "asker" not in waiting.message
