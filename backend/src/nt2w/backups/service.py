"""What other features may ask about backups: the latest run and the latest success (WI-027)."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.backups.tables import BackupRun


@dataclass(frozen=True)
class Backup:
    """One backup the backup service tried."""

    started_at: datetime
    finished_at: datetime
    succeeded: bool
    file_name: str | None
    size_bytes: int | None
    failure: str | None
    """Why it failed, in a few words; None when it succeeded."""


@dataclass(frozen=True)
class BackupState:
    latest: Backup | None
    """The most recent backup, whether it worked or not; None before the first."""
    latest_success: Backup | None
    """The most recent backup that worked; None if none has."""


async def latest_backup(session: AsyncSession) -> BackupState:
    """The latest backup and the latest successful one, by when they finished.

    A backup that could not reach the database is not recorded at all, so a
    caller judging whether backups are healthy must look at the age of
    `latest_success` as well as at whether `latest` failed.
    """
    newest_first = select(BackupRun).order_by(BackupRun.finished_at.desc()).limit(1)
    latest = await session.scalar(newest_first)
    latest_success = (
        latest
        if latest is None or latest.succeeded
        else await session.scalar(newest_first.where(BackupRun.succeeded))
    )
    return BackupState(latest=_backup(latest), latest_success=_backup(latest_success))


def _backup(run: BackupRun | None) -> Backup | None:
    if run is None:
        return None
    return Backup(
        started_at=run.started_at,
        finished_at=run.finished_at,
        succeeded=run.succeeded,
        file_name=run.file_name,
        size_bytes=run.size_bytes,
        failure=run.failure,
    )
