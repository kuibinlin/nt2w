"""How a user's sync requests are going: each run's progress, read from the run and its job (FR-06).

Progress is never stored apart from the runs and jobs it comes from, so that
it cannot disagree with them. A run still marked pending whose job has ended
is shown as failed: its worker was killed, or its save failed, on the job's
last attempt (WI-015), and nothing will finish it.

Every query names the user, so another user's request is not found, exactly
as a missing one.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.channels.tables import Channel, SyncRequest, SyncRun, SyncStatus
from n2watch.core.pagination import ListPosition
from n2watch.jobs.tables import JobStatus, ProcessingJob

UNFINISHED_JOB_STATUSES = (JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.RETRY_WAIT)


class Progress(StrEnum):
    PENDING = "pending"
    """Waiting for a worker, or to be tried again."""
    RUNNING = "running"
    """YouTube is being asked; for a request: some of its runs have finished, others not."""
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    """For a request: every run has finished and at least one failed."""
    CANCELLED = "cancelled"
    """The subscription was paused or removed first; for a request: all of its runs were."""


class SyncRequestNotFound(Exception):
    """No such request of this user's: missing, or someone else's."""


@dataclass(frozen=True)
class RunProgress:
    run: SyncRun
    channel: Channel
    progress: Progress


@dataclass(frozen=True)
class RequestProgress:
    request: SyncRequest
    runs: list[RunProgress]
    """In the order of the channels' names."""

    @property
    def progress(self) -> Progress:
        progresses = {run.progress for run in self.runs}
        if progresses & {Progress.PENDING, Progress.RUNNING}:
            return Progress.PENDING if progresses == {Progress.PENDING} else Progress.RUNNING
        if Progress.FAILED in progresses:
            return Progress.FAILED
        if progresses == {Progress.CANCELLED}:
            return Progress.CANCELLED
        return Progress.SUCCEEDED


def run_progress(run_status: SyncStatus, job_status: JobStatus) -> Progress:
    if run_status != SyncStatus.PENDING:
        return Progress(run_status.value)
    if job_status == JobStatus.RUNNING:
        return Progress.RUNNING
    if job_status in UNFINISHED_JOB_STATUSES:
        return Progress.PENDING
    return Progress.FAILED  # the job ended and nothing will mark the run


async def list_requests(
    session: AsyncSession, user_id: uuid.UUID, limit: int, after: ListPosition | None
) -> list[RequestProgress]:
    """The user's requests, newest first, starting after a position in that order."""
    statement = (
        select(SyncRequest)
        .where(SyncRequest.user_id == user_id)
        .order_by(SyncRequest.created_at.desc(), SyncRequest.id.desc())
        .limit(limit)
    )
    if after is not None:
        statement = statement.where(
            tuple_(SyncRequest.created_at, SyncRequest.id) < (after.time, after.id)
        )
    async with session.begin():
        requests = list(await session.scalars(statement))
        return await _with_runs(session, requests)


async def get_request(
    session: AsyncSession, user_id: uuid.UUID, request_id: uuid.UUID
) -> RequestProgress:
    """One of the user's requests and its runs.

    Raises:
        SyncRequestNotFound: it does not exist, or is not this user's.
    """
    async with session.begin():
        request = await session.scalar(
            select(SyncRequest).where(SyncRequest.id == request_id, SyncRequest.user_id == user_id)
        )
        if request is None:
            raise SyncRequestNotFound
        [found] = await _with_runs(session, [request])
        return found


async def _with_runs(
    session: AsyncSession, requests: Sequence[SyncRequest]
) -> list[RequestProgress]:
    """The requests with their runs, each run's channel and progress, in one query."""
    rows = await session.execute(
        select(SyncRun, Channel, ProcessingJob.status)
        .join(Channel, Channel.id == SyncRun.channel_id)
        .join(ProcessingJob, ProcessingJob.id == SyncRun.job_id)
        .where(SyncRun.request_id.in_([request.id for request in requests]))
        .order_by(Channel.name, Channel.youtube_channel_id)
    )
    runs_by_request: dict[uuid.UUID, list[RunProgress]] = defaultdict(list)
    for run, channel, job_status in rows.tuples():
        runs_by_request[run.request_id].append(
            RunProgress(run, channel, run_progress(run.status, JobStatus(job_status)))
        )
    return [RequestProgress(request, runs_by_request[request.id]) for request in requests]
