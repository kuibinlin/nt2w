"""The Admin jobs overview as the API answers it (`GET /admin/jobs`)."""

import uuid
from datetime import datetime

from pydantic import BaseModel

from nt2w.jobs.tables import JobStage


class StageQueueResponse(BaseModel):
    stage: JobStage
    waiting: int
    """Queued, or waiting to retry."""
    waiting_to_retry: int
    running: int
    oldest_due_seconds: float | None
    """How long the oldest job that may start now has waited to start; null when none may."""


class StageOutcomesResponse(BaseModel):
    stage: JobStage
    succeeded: int
    failed: int
    retried: int
    """Finished jobs that needed more than one attempt."""


class SchedulerStatusResponse(BaseModel):
    last_beat_at: datetime | None
    """When the scheduler last finished a tick; null if it never has."""
    age_seconds: float | None
    is_stale: bool
    stale_after_minutes: int


class FailedJobResponse(BaseModel):
    id: uuid.UUID
    stage: JobStage
    error_class: str | None
    """The kind of error, such as `DownloadFailed`; never its message."""
    attempts: int
    finished_at: datetime


class OpenAlertResponse(BaseModel):
    condition: str
    subject: str
    message: str
    raised_at: datetime
    notified_at: datetime | None
    """When it was last tried on administrators' destinations; null if never."""


class JobsOverviewResponse(BaseModel):
    queues: list[StageQueueResponse]
    outcomes: list[StageOutcomesResponse]
    window_hours: int
    """The outcomes cover jobs that finished within this many hours."""
    scheduler: SchedulerStatusResponse
    failed_jobs: list[FailedJobResponse]
    alerts: list[OpenAlertResponse]
