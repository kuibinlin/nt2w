"""WI-019 C9: a run's progress from its own status and its job's, and a request's from its runs'."""

from typing import Any

import pytest

from n2watch.channels.tables import SyncStatus
from n2watch.jobs.tables import JobStatus
from n2watch.scheduling.progress import Progress, RequestProgress, RunProgress, run_progress


@pytest.mark.parametrize(
    ("run_status", "job_status", "expected"),
    [
        (SyncStatus.PENDING, JobStatus.QUEUED, Progress.PENDING),
        (SyncStatus.PENDING, JobStatus.RETRY_WAIT, Progress.PENDING),
        (SyncStatus.PENDING, JobStatus.RUNNING, Progress.RUNNING),
        # The job ended and nothing marked the run: it will never finish (WI-015 follow-up).
        (SyncStatus.PENDING, JobStatus.FAILED, Progress.FAILED),
        (SyncStatus.SUCCEEDED, JobStatus.SUCCEEDED, Progress.SUCCEEDED),
        (SyncStatus.FAILED, JobStatus.FAILED, Progress.FAILED),
        (SyncStatus.CANCELLED, JobStatus.SUCCEEDED, Progress.CANCELLED),
        # A shared job still running for another user's run; this one already ended.
        (SyncStatus.SUCCEEDED, JobStatus.RUNNING, Progress.SUCCEEDED),
    ],
)
def test_c9_a_runs_progress(
    run_status: SyncStatus, job_status: JobStatus, expected: Progress
) -> None:
    assert run_progress(run_status, job_status) == expected


def request_of(*progresses: Progress) -> RequestProgress:
    no_row: Any = None
    return RequestProgress(
        no_row, [RunProgress(no_row, no_row, progress) for progress in progresses]
    )


@pytest.mark.parametrize(
    ("progresses", "expected"),
    [
        ((Progress.PENDING, Progress.PENDING), Progress.PENDING),
        ((Progress.PENDING, Progress.RUNNING), Progress.RUNNING),
        ((Progress.PENDING, Progress.SUCCEEDED), Progress.RUNNING),
        ((Progress.FAILED, Progress.PENDING), Progress.RUNNING),
        ((Progress.SUCCEEDED, Progress.CANCELLED), Progress.SUCCEEDED),
        ((Progress.SUCCEEDED, Progress.FAILED), Progress.FAILED),
        ((Progress.CANCELLED, Progress.CANCELLED), Progress.CANCELLED),
    ],
)
def test_c9_a_requests_progress(progresses: tuple[Progress, ...], expected: Progress) -> None:
    assert request_of(*progresses).progress == expected
