"""The conditions that raise alerts, and the one place that lists them (spec §17.8, ADR-0021).

A condition is an async function given a `CheckContext`; it returns one
`Finding` for each thing it finds wrong, and none when all is well. A finding
names its subject (a stage, a path, or "" for the whole instance), so that one
condition can raise an alert per stage, and says what was found, with its
value and threshold, in words for administrators. It must not quote outside
text: no titles, transcripts, emails, platform answers or job error messages.

Adding a condition is a function here (or in its own feature, imported here),
one entry in `CONDITIONS`, its thresholds as settings, and its tests. The
health check (`alerts.py`) raises, sends and resolves alerts for every entry.
"""

import shutil
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import NamedTuple

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.accounts.tables import User, UserStatus
from nt2w.backups.service import latest_backup
from nt2w.core.settings import Settings
from nt2w.jobs.service import JobPostponed
from nt2w.jobs.tables import WAITING_STATUSES, JobStage, JobStatus, ProcessingJob
from nt2w.operations.ages import seconds_since
from nt2w.operations.heartbeats import SCHEDULER
from nt2w.operations.tables import Heartbeat

POSTPONED_CLASS = JobPostponed.__name__
"""The error class of a postponed job (`jobs.service.postpone_job`): waiting, not failing."""

STAGE_NAMES = {
    JobStage.NOOP: "No-op",
    JobStage.DISCOVERY: "Discovery",
    JobStage.PROCESS_VIDEO: "Download and transcription",
    JobStage.SUMMARISE_VIDEO: "Summary",
    JobStage.DELIVERY: "Notification",
}

GIB = 1024**3


class DiskUsage(NamedTuple):
    total_bytes: int
    free_bytes: int


def read_disk_usage(path: Path) -> DiskUsage:
    usage = shutil.disk_usage(path)
    return DiskUsage(usage.total, usage.free)


@dataclass(frozen=True)
class CheckContext:
    """What a condition may look at. Tests give a fake `disk_usage`."""

    session: AsyncSession
    settings: Settings
    disk_usage: Callable[[Path], DiskUsage]


@dataclass(frozen=True)
class Finding:
    subject: str
    message: str


type Condition = Callable[[CheckContext], Awaitable[list[Finding]]]


async def disk_free(context: CheckContext) -> list[Finding]:
    """The watched disk has less free space than the threshold."""
    path = context.settings.alert_disk_path
    threshold = context.settings.alert_disk_free_percent
    usage = context.disk_usage(path)
    free_percent = usage.free_bytes * 100 / usage.total_bytes
    if free_percent >= threshold:
        return []
    return [
        Finding(
            str(path),
            f"Disk space is low at {path}: {free_percent:.1f}% free "
            f"({usage.free_bytes / GIB:.1f} GiB of {usage.total_bytes / GIB:.1f} GiB); "
            f"the alert is at {threshold}%.",
        )
    ]


async def scheduler_stale(context: CheckContext) -> list[Finding]:
    """The scheduler has not finished a tick for longer than the threshold, or never has."""
    threshold_minutes = context.settings.alert_scheduler_stale_minutes
    age_seconds: float | None = await context.session.scalar(
        select(seconds_since(Heartbeat.beat_at)).where(Heartbeat.service == SCHEDULER)
    )
    if age_seconds is None:
        return [Finding("", "The scheduler has never finished a tick: no scheduled check starts.")]
    if age_seconds < threshold_minutes * 60:
        return []
    return [
        Finding(
            "",
            f"The scheduler last finished a tick {_minutes(age_seconds)} ago; the alert is at "
            f"{threshold_minutes} minutes. Scheduled checks are not starting.",
        )
    ]


async def queue_wait(context: CheckContext) -> list[Finding]:
    """A stage's oldest due job has waited longer than the threshold, and none of its jobs has started meanwhile.

    Due means its retry delay or postponement is over: a job waiting for its
    own time is not stuck. A stage whose worker is running a job, or started
    one within the threshold, is working through a backlog, not stalled.
    Each stage is its own subject.
    """
    threshold_minutes = context.settings.alert_queue_wait_minutes
    since = func.now() - timedelta(minutes=threshold_minutes)
    busy_stages = select(ProcessingJob.stage).where(
        or_(ProcessingJob.status == JobStatus.RUNNING, ProcessingJob.claimed_at >= since)
    )
    oldest_due = func.min(ProcessingJob.available_at)
    stalled_stages = await context.session.execute(
        select(ProcessingJob.stage, func.count(), seconds_since(oldest_due))
        .where(
            ProcessingJob.status.in_(WAITING_STATUSES),
            ProcessingJob.available_at <= func.now(),
            ProcessingJob.stage.not_in(busy_stages),
        )
        .group_by(ProcessingJob.stage)
        .having(oldest_due <= since)
        .order_by(ProcessingJob.stage)
    )
    return [
        Finding(
            stage,
            f"{_stage_name(stage)}: {due_jobs} due {_jobs(due_jobs)} waiting, the oldest for "
            f"{_minutes(waited_seconds)}, and none started in the last {threshold_minutes} "
            "minutes. Check that its worker is running.",
        )
        for stage, due_jobs, waited_seconds in stalled_stages
    ]


async def stage_failures(context: CheckContext) -> list[Finding]:
    """A stage had at least the threshold of failed attempts within the window.

    A failed attempt is a job that failed for good in the window, or one now
    waiting to retry after an attempt that began in the window. A postponed
    job is waiting, not failing. Each stage is its own subject; the message
    names the most frequent error class, never an error's text.
    """
    settings = context.settings
    since = func.now() - timedelta(minutes=settings.alert_failure_window_minutes)
    failed_attempt = or_(
        and_(ProcessingJob.status == JobStatus.FAILED, ProcessingJob.finished_at >= since),
        and_(
            ProcessingJob.status == JobStatus.RETRY_WAIT,
            ProcessingJob.last_error_class != POSTPONED_CLASS,
            ProcessingJob.claimed_at >= since,
        ),
    )
    failures = func.count()
    failing_stages = await context.session.execute(
        select(
            ProcessingJob.stage,
            failures,
            func.mode().within_group(ProcessingJob.last_error_class),
        )
        .where(failed_attempt)
        .group_by(ProcessingJob.stage)
        .having(failures >= settings.alert_failures)
        .order_by(ProcessingJob.stage)
    )
    return [
        Finding(
            stage,
            f"{_stage_name(stage)}: {failed_jobs} {_jobs(failed_jobs)} failed in the last "
            f"{settings.alert_failure_window_minutes} minutes (the alert is at "
            f"{settings.alert_failures}), most often with {error_class}.",
        )
        for stage, failed_jobs, error_class in failing_stages
    ]


async def backup(context: CheckContext) -> list[Finding]:
    """The latest backup failed, or none has worked for longer than the threshold.

    A backup that cannot reach the database records nothing, so the age of the
    last success is what catches a backup service that stopped or cannot
    connect. Before any backup has worked, the age is counted from the first
    account, so that a new installation is not alerted on in its first hours.
    """
    max_age_hours = context.settings.alert_backup_max_age_hours
    state = await latest_backup(context.session)
    now = await context.session.scalar(select(func.now()))
    assert now is not None  # now() is never NULL
    if state.latest is not None and not state.latest.succeeded:
        return [
            Finding(
                "",
                f"The latest backup failed {_hours(now - state.latest.finished_at)} ago: "
                f"{state.latest.failure}.",
            )
        ]
    if state.latest_success is not None:
        age = now - state.latest_success.finished_at
        if age < timedelta(hours=max_age_hours):
            return []
        return [
            Finding(
                "",
                f"The last backup that worked finished {_hours(age)} ago; the alert is at "
                f"{max_age_hours} hours. Check that the backup service is running.",
            )
        ]
    first_account_at = await context.session.scalar(select(func.min(User.created_at)))
    if first_account_at is None or now - first_account_at < timedelta(hours=max_age_hours):
        return []
    return [
        Finding(
            "",
            f"No backup has worked yet, {_hours(now - first_account_at)} after the first account "
            f"was made; the alert is at {max_age_hours} hours. Check that the backup service "
            "is running.",
        )
    ]


async def accounts_waiting(context: CheckContext) -> list[Finding]:
    """Someone has asked for an account and waits for an administrator to approve or reject it.

    It says how many, never who: a username or email in a request is the
    asker's own text.
    """
    waiting = await context.session.scalar(
        select(func.count()).select_from(User).where(User.status == UserStatus.PENDING)
    )
    if not waiting:
        return []
    requests = "1 account request is" if waiting == 1 else f"{waiting} account requests are"
    return [Finding("", f"{requests} waiting for an administrator's approval.")]


CONDITIONS: Mapping[str, Condition] = {
    "disk_free": disk_free,
    "scheduler_stale": scheduler_stale,
    "queue_wait": queue_wait,
    "stage_failures": stage_failures,
    "backup": backup,
    "accounts_waiting": accounts_waiting,
}
"""Every condition the health check evaluates, by the name its alerts are stored under. Names are permanent."""


def _stage_name(stage: str) -> str:
    return STAGE_NAMES.get(JobStage(stage), stage)


def _jobs(count: int) -> str:
    return "job" if count == 1 else "jobs"


def _hours(age: timedelta) -> str:
    hours = int(age.total_seconds() // 3600)
    return "1 hour" if hours == 1 else f"{hours} hours"


def _minutes(seconds: float) -> str:
    minutes = int(seconds // 60)
    return "1 minute" if minutes == 1 else f"{minutes} minutes"
