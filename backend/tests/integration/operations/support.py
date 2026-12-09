"""What the operations tests share: accounts in any role and state, jobs in any state, and reading alerts back."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, insert, select, update

from nt2w.accounts.tables import User, UserRole, UserStatus
from nt2w.jobs.tables import JobStage, JobStatus, ProcessingJob
from nt2w.operations.tables import Alert
from tests.integration.notifications.support import Sessions

# Must never leave the database through an alert, the overview or the metrics:
# it stands for a platform's answer or a transcript quoted in an error.
ERROR_TEXT_MARKER = "quoted-transcript-words-xyzzy"


async def add_account(
    sessions: Sessions,
    username: str,
    role: UserRole = UserRole.USER,
    status: UserStatus = UserStatus.ACTIVE,
) -> uuid.UUID:
    async with sessions.begin() as session:
        user_id: uuid.UUID | None = await session.scalar(
            insert(User)
            .values(
                username=username,
                email=f"{username}@example.org",
                password_hash="not a real hash",
                role=role,
                status=status,
            )
            .returning(User.id)
        )
    assert user_id is not None
    return user_id


async def add_job(
    sessions: Sessions,
    stage: JobStage,
    status: JobStatus,
    *,
    ago: timedelta = timedelta(0),
    attempts: int = 1,
    error_class: str | None = None,
) -> uuid.UUID:
    """A job in `status`, its times set `ago` before now as that status leaves them.

    Waiting jobs became due `ago`; running and retrying jobs were claimed
    `ago` (a retrying one is due again in an hour); finished jobs finished `ago`.
    """
    moment = func.now() - ago
    values: dict[str, object] = {
        "id": uuid.uuid4(),
        "job_key": f"test:{uuid.uuid4()}",
        "stage": stage,
        "status": status,
        "attempts": attempts,
        "created_at": moment,
        "available_at": moment,
    }
    if status in (JobStatus.RUNNING, JobStatus.RETRY_WAIT):
        values["claimed_at"] = moment
    if status == JobStatus.RETRY_WAIT:
        values["available_at"] = func.now() + timedelta(hours=1)
    if status in (JobStatus.SUCCEEDED, JobStatus.FAILED):
        values["finished_at"] = moment
    if error_class is not None:
        values["last_error_class"] = error_class
        values["last_error"] = f"{error_class}: {ERROR_TEXT_MARKER}"
    async with sessions.begin() as session:
        await session.execute(insert(ProcessingJob).values(**values))
    return uuid.UUID(str(values["id"]))


async def alerts(sessions: Sessions) -> list[Alert]:
    """Every alert, oldest first."""
    async with sessions() as session:
        return list(await session.scalars(select(Alert).order_by(Alert.raised_at, Alert.id)))


async def notified_long_ago(sessions: Sessions, hours: int) -> None:
    """Move every open alert's last notice `hours` into the past."""
    async with sessions.begin() as session:
        await session.execute(
            update(Alert)
            .where(Alert.resolved_at.is_(None))
            .values(notified_at=func.now() - timedelta(hours=hours))
        )


async def database_now(sessions: Sessions) -> datetime:
    async with sessions() as session:
        now: datetime | None = await session.scalar(select(func.now()))
    assert now is not None
    return now
