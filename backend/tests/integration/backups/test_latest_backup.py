"""WI-027 C3: `latest_backup` gives the latest backup and the latest successful one.

The rows are written here as the backup service writes them; that the service
writes them is tested in test_backup_service.py.
"""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.backups.service import Backup, latest_backup
from nt2w.backups.tables import BackupRun
from nt2w.core.database import create_database_engine
from nt2w.core.settings import Settings

NIGHT = datetime(2026, 12, 9, 3, 0, tzinfo=UTC)


@pytest.fixture
async def session(migrated_database_url: str) -> AsyncIterator[AsyncSession]:
    engine = create_database_engine(Settings(database_url=SecretStr(migrated_database_url)))
    try:
        async with AsyncSession(engine) as session:
            yield session
    finally:
        await engine.dispose()


async def record(session: AsyncSession, finished_at: datetime, succeeded: bool) -> None:
    file_name = f"nt2w-{finished_at:%Y%m%dT%H%M%SZ}.dump"
    await session.execute(
        insert(BackupRun).values(
            started_at=finished_at - timedelta(minutes=2),
            finished_at=finished_at,
            succeeded=succeeded,
            file_name=file_name if succeeded else None,
            size_bytes=12_345 if succeeded else None,
            failure=None if succeeded else "pg_dump failed; see the backup service's log",
        )
    )
    await session.commit()


async def test_c3_before_any_backup_there_is_none(session: AsyncSession) -> None:
    state = await latest_backup(session)

    assert state.latest is None
    assert state.latest_success is None


async def test_c3_a_success_is_both_the_latest_and_the_latest_success(
    session: AsyncSession,
) -> None:
    await record(session, NIGHT - timedelta(days=1), succeeded=True)
    await record(session, NIGHT, succeeded=True)

    state = await latest_backup(session)

    expected = Backup(
        started_at=NIGHT - timedelta(minutes=2),
        finished_at=NIGHT,
        succeeded=True,
        file_name="nt2w-20261209T030000Z.dump",
        size_bytes=12_345,
        failure=None,
    )
    assert state.latest == expected
    assert state.latest_success == expected


async def test_c3_a_failure_after_a_success_is_the_latest_and_the_success_is_still_known(
    session: AsyncSession,
) -> None:
    await record(session, NIGHT - timedelta(days=1), succeeded=True)
    await record(session, NIGHT, succeeded=False)

    state = await latest_backup(session)

    assert state.latest is not None
    assert not state.latest.succeeded
    assert state.latest.failure == "pg_dump failed; see the backup service's log"
    assert state.latest.file_name is None
    assert state.latest_success is not None
    assert state.latest_success.finished_at == NIGHT - timedelta(days=1)


async def test_c3_only_failures_have_no_latest_success(session: AsyncSession) -> None:
    await record(session, NIGHT, succeeded=False)

    state = await latest_backup(session)

    assert state.latest is not None
    assert state.latest_success is None


async def test_c3_a_success_without_its_file_or_a_failure_without_its_reason_is_refused(
    session: AsyncSession,
) -> None:
    for incomplete in (
        {"succeeded": True, "file_name": None, "size_bytes": 1, "failure": None},
        {"succeeded": False, "file_name": None, "size_bytes": None, "failure": None},
    ):
        with pytest.raises(IntegrityError, match="ck_backup_runs_outcome"):
            await session.execute(
                insert(BackupRun).values(started_at=NIGHT, finished_at=NIGHT, **incomplete)
            )
        await session.rollback()
