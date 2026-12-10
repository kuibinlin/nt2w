"""The Admin jobs overview: the queue, recent outcomes, the scheduler's heartbeat, failed jobs and open alerts (spec §17.8).

Read from PostgreSQL only, for administrators (`jobs_overview`) and for the
metrics endpoint (`read_overview`, after its route has checked the reader).
For a failure it shows the job's error class and the video it was about,
never the error message, which can quote outside text such as a platform's
answer or a transcript. An administrator sees that video whether or not they
follow its channel, since the page is for tracing failures; each video says
whether the administrator can open its page.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.accounts.tables import User, UserRole
from nt2w.channels.service import video_is_visible_to
from nt2w.core.settings import Settings
from nt2w.jobs.tables import (
    ACTIVE_JOB_CONDITION,
    WAITING_STATUSES,
    JobStage,
    JobStatus,
    ProcessingJob,
)
from nt2w.notifications.administrators import administrator_destination_count
from nt2w.operations.ages import seconds_since
from nt2w.operations.heartbeats import SCHEDULER
from nt2w.operations.tables import Alert, Heartbeat
from nt2w.videos.tables import Video

RECENT_HOURS = 24
FAILED_JOBS_SHOWN = 20

# The no-op stage only proves the queue; nobody runs it in production.
SHOWN_STAGES = tuple(stage for stage in JobStage if stage != JobStage.NOOP)


class NotPermitted(Exception):
    """Only an administrator may see the overview."""


@dataclass(frozen=True)
class StageQueue:
    stage: JobStage
    waiting: int
    """Queued, or waiting to retry."""
    waiting_to_retry: int
    running: int
    oldest_due_seconds: float | None
    """How long the oldest job that may start now has waited to start; None when none may."""


@dataclass(frozen=True)
class StageOutcomes:
    """Jobs of a stage that finished in the last `RECENT_HOURS`."""

    stage: JobStage
    succeeded: int
    failed: int
    retried: int
    """Those that needed more than one attempt, whether they then succeeded or failed."""


@dataclass(frozen=True)
class SchedulerStatus:
    last_beat_at: datetime | None
    age_seconds: float | None
    is_stale: bool
    stale_after_minutes: int


@dataclass(frozen=True)
class FailedJobVideo:
    youtube_video_id: str
    title: str | None
    youtube_url: str
    can_open: bool
    """Whether the administrator reading follows its channel, so that its NT2W page opens for them."""


@dataclass(frozen=True)
class FailedJob:
    id: uuid.UUID
    stage: JobStage
    error_class: str | None
    attempts: int
    finished_at: datetime
    video: FailedJobVideo | None
    """The video the job was about; None for discovery, which is about a channel."""


@dataclass(frozen=True)
class OpenAlert:
    condition: str
    subject: str
    message: str
    raised_at: datetime
    notified_at: datetime | None


@dataclass(frozen=True)
class JobsOverview:
    queues: list[StageQueue]
    outcomes: list[StageOutcomes]
    window_hours: int
    scheduler: SchedulerStatus
    alerts: list[OpenAlert]
    """Open alerts, newest first."""


@dataclass(frozen=True)
class AdministratorsJobsOverview(JobsOverview):
    """The overview as one administrator sees it on the Admin jobs page."""

    failed_jobs: list[FailedJob]
    """The latest jobs that failed for good, newest first."""
    alert_destinations: int
    """How many of this administrator's own destinations alerts are sent to."""


async def jobs_overview(
    session: AsyncSession, user: User, settings: Settings
) -> AdministratorsJobsOverview:
    """The overview, for an administrator.

    Raises:
        NotPermitted: the user is not an administrator.
    """
    if user.role != UserRole.ADMIN:
        raise NotPermitted
    shared = await read_overview(session, settings)
    return AdministratorsJobsOverview(
        **vars(shared),
        failed_jobs=await _failed_jobs(session, user.id),
        alert_destinations=await administrator_destination_count(session, user.id),
    )


async def read_overview(session: AsyncSession, settings: Settings) -> JobsOverview:
    """The overview's numbers, for a caller that has already checked who is reading it."""
    return JobsOverview(
        queues=await _queues(session),
        outcomes=await _outcomes(session),
        window_hours=RECENT_HOURS,
        scheduler=await _scheduler(session, settings),
        alerts=await _open_alerts(session),
    )


async def _queues(session: AsyncSession) -> list[StageQueue]:
    is_waiting = ProcessingJob.status.in_(WAITING_STATUSES)
    is_due = is_waiting & (ProcessingJob.available_at <= func.now())
    rows = await session.execute(
        select(
            ProcessingJob.stage,
            func.count().filter(is_waiting),
            func.count().filter(ProcessingJob.status == JobStatus.RETRY_WAIT),
            func.count().filter(ProcessingJob.status == JobStatus.RUNNING),
            seconds_since(func.min(ProcessingJob.available_at).filter(is_due)),
        )
        .where(ACTIVE_JOB_CONDITION)
        .group_by(ProcessingJob.stage)
    )
    by_stage = {row[0]: row for row in rows}
    queues = []
    for stage in SHOWN_STAGES:
        row = by_stage.get(stage)
        if row is None:
            queues.append(StageQueue(stage, 0, 0, 0, None))
        else:
            _, waiting, waiting_to_retry, running, oldest_due_seconds = row
            queues.append(StageQueue(stage, waiting, waiting_to_retry, running, oldest_due_seconds))
    return queues


async def _outcomes(session: AsyncSession) -> list[StageOutcomes]:
    rows = await session.execute(
        select(
            ProcessingJob.stage,
            func.count().filter(ProcessingJob.status == JobStatus.SUCCEEDED),
            func.count().filter(ProcessingJob.status == JobStatus.FAILED),
            func.count().filter(ProcessingJob.attempts > 1),
        )
        .where(ProcessingJob.finished_at >= func.now() - timedelta(hours=RECENT_HOURS))
        .group_by(ProcessingJob.stage)
    )
    by_stage = {stage: (succeeded, failed, retried) for stage, succeeded, failed, retried in rows}
    return [StageOutcomes(stage, *by_stage.get(stage, (0, 0, 0))) for stage in SHOWN_STAGES]


async def _scheduler(session: AsyncSession, settings: Settings) -> SchedulerStatus:
    threshold_minutes = settings.alert_scheduler_stale_minutes
    row = (
        await session.execute(
            select(Heartbeat.beat_at, seconds_since(Heartbeat.beat_at)).where(
                Heartbeat.service == SCHEDULER
            )
        )
    ).one_or_none()
    if row is None:
        return SchedulerStatus(None, None, is_stale=True, stale_after_minutes=threshold_minutes)
    beat_at, age_seconds = row
    return SchedulerStatus(
        beat_at,
        age_seconds,
        is_stale=age_seconds >= threshold_minutes * 60,
        stale_after_minutes=threshold_minutes,
    )


async def _failed_jobs(session: AsyncSession, reader_id: uuid.UUID) -> list[FailedJob]:
    rows = await session.execute(
        select(
            ProcessingJob.id,
            ProcessingJob.stage,
            ProcessingJob.last_error_class,
            ProcessingJob.attempts,
            ProcessingJob.finished_at,
            Video.youtube_video_id,
            Video.title,
            Video.youtube_url,
            video_is_visible_to(reader_id, Video.channel_id),
        )
        # Not the access rule's join: administrators trace any video's failure here.
        .outerjoin(Video, Video.id == ProcessingJob.video_id)
        .where(ProcessingJob.status == JobStatus.FAILED, ProcessingJob.stage != JobStage.NOOP)
        .order_by(ProcessingJob.finished_at.desc(), ProcessingJob.id)
        .limit(FAILED_JOBS_SHOWN)
    )
    failed_jobs = []
    for row in rows:
        job_id, stage, error_class, attempts, finished_at = row[:5]
        youtube_video_id, title, youtube_url, can_open = row[5:]
        assert finished_at is not None  # a job that failed for good always has its finish time
        video = (
            None  # a discovery job, which is about a channel
            if youtube_video_id is None
            else FailedJobVideo(youtube_video_id, title, youtube_url, can_open)
        )
        failed_jobs.append(
            FailedJob(job_id, JobStage(stage), error_class, attempts, finished_at, video)
        )
    return failed_jobs


async def _open_alerts(session: AsyncSession) -> list[OpenAlert]:
    alerts = await session.scalars(
        select(Alert).where(Alert.resolved_at.is_(None)).order_by(Alert.raised_at.desc())
    )
    return [
        OpenAlert(alert.condition, alert.subject, alert.message, alert.raised_at, alert.notified_at)
        for alert in alerts
    ]
