"""The job and outbox tables: PostgreSQL's record of what must run, and of what has been sent to Redis."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from nt2w.core.database import Base


class JobStage(StrEnum):
    NOOP = "noop"
    """Does nothing: proves the queue (WI-008)."""
    DISCOVERY = "discovery"
    """Finds a channel's uploads for one sync run (WI-015)."""
    PROCESS_VIDEO = "process_video"
    """Downloads a video's audio and transcribes it (WI-014; OD-35: one job does both).

    Queued by discovery (WI-015), at most once per video; its `video_id` says which.
    """
    SUMMARISE_VIDEO = "summarise_video"
    """Writes the summary of a video's completed transcript; queued by `process_video` (WI-017)."""
    DELIVERY = "delivery"
    """Sends one notification delivery: one message about a video to one destination (WI-022).

    Queued with its delivery by `notifications.deliveries.enqueue_deliveries`.
    """


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    RETRY_WAIT = "retry_wait"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


WAITING_STATUSES = (JobStatus.QUEUED, JobStatus.RETRY_WAIT)

# Literal SQL, not bound parameters, written as the migration writes it.
ACTIVE_JOB_CONDITION = text("status IN ('queued', 'running', 'retry_wait')")


def _one_of(column: str, values: type[StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(value.value) for value in values)})"


class ProcessingJob(Base):
    """One unit of work. Its row, not a Redis message, decides whether and by whom it runs."""

    __tablename__ = "processing_jobs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_key: Mapped[str] = mapped_column(Text)
    """What the job is for; only one job per key may be active (queued, running or waiting)."""
    stage: Mapped[str] = mapped_column(Text)
    video_id: Mapped[uuid.UUID | None]
    """The video a pipeline stage works on; empty for jobs that are not about one video.

    No foreign key: the jobs package stands on its own, and the dispatcher
    loads no other feature's tables.
    """
    status: Mapped[str] = mapped_column(Text, default=JobStatus.QUEUED)
    attempts: Mapped[int] = mapped_column(default=0)
    """Claims so far; a lease that expired counts as one."""
    fencing_token: Mapped[int] = mapped_column(default=0)
    """Increased by every claim; a worker's writes count only while it still holds the latest."""
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    """The job may not be claimed before this time (its retry delay)."""
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    postponed_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When the job was first postponed: how long it may wait is counted from here (ADR-0013)."""
    last_error: Mapped[str | None] = mapped_column(Text)
    """Why the last attempt failed or waits, for logs and the job's own record; may quote outside text."""
    last_error_class: Mapped[str | None] = mapped_column(Text)
    """The kind of that failure, such as `DownloadFailed` or `LeaseExpired`: what administrators are shown (WI-026)."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint(_one_of("stage", JobStage), name="stage"),
        CheckConstraint(_one_of("status", JobStatus), name="status"),
        Index(
            "uq_processing_jobs_active_job_key",
            "job_key",
            unique=True,
            postgresql_where=ACTIVE_JOB_CONDITION,
        ),
        # One processing job per video (FR-08): finding the video again while
        # its job is active, or after it succeeded, does not queue it again.
        # After a failure it may: a stream that was not yet watchable, or a
        # longer outage than the retries covered, gets another chance.
        Index(
            "uq_processing_jobs_process_video_not_failed",
            "video_id",
            unique=True,
            postgresql_where=text("stage = 'process_video' AND status <> 'failed'"),
        ),
        # The Admin jobs page and the metrics count active jobs by stage and
        # find the oldest due one (WI-026).
        Index(
            "ix_processing_jobs_active_stage_available_at",
            "stage",
            "available_at",
            postgresql_where=ACTIVE_JOB_CONDITION,
        ),
        # ... and count the jobs that finished recently.
        Index("ix_processing_jobs_finished_at", "finished_at"),
        # The dispatcher looks for running jobs whose lease has expired.
        Index(
            "ix_processing_jobs_running_lease_expires_at",
            "lease_expires_at",
            postgresql_where=text("status = 'running'"),
        ),
        # A video's jobs of one stage, such as the newest `process_video` job
        # each video in a list shows its state by (WI-030). Not partial: a
        # prepared statement's stage is a parameter, which cannot prove a
        # partial index's condition.
        Index("ix_processing_jobs_video_id_stage", "video_id", "stage"),
    )


class OutboxEvent(Base):
    """A job's message to Redis, waiting to be published or already sent.

    One row per job. A retry, a reclaimed lease or a replay after Redis lost the
    message clears `published_at` again, so that the dispatcher sends it anew.
    """

    __tablename__ = "outbox_events"

    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("processing_jobs.id", ondelete="CASCADE"), primary_key=True
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    """Not published before this time, which is the job's own."""
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When Redis accepted the message; empty while the event waits to be sent."""

    __table_args__ = (
        Index(
            "ix_outbox_events_unpublished_available_at",
            "available_at",
            postgresql_where=text("published_at IS NULL"),
        ),
    )
