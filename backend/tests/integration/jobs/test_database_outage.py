"""A worker rides out a PostgreSQL restart: it claims once the database is back, and saves the
result it finished meanwhile without running the work again (WI-025 follow-ups, spec §17.3).

The worker connects through a relay that the test cuts (database_outage.py), so
the driver meets the errors of a real restart: open connections dropped and new
ones refused.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

import pytest
from psycopg.errors import DeadlockDetected
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.core.database import create_database_engine
from nt2w.core.settings import JobSettings
from nt2w.jobs.service import Lease, claim_job, reclaim_expired_leases
from nt2w.jobs.tables import JobStatus
from nt2w.jobs.worker import CLAIM_ATTEMPTS, SaveResult, run_job
from tests.integration.jobs.database_outage import InterruptibleDatabase, interruptible_database
from tests.integration.jobs.harness import (
    WAIT_TIMEOUT_SECONDS,
    age_lease,
    enqueue_noop_job,
    load_job,
    make_due,
    wait_until,
)

Sessions = async_sessionmaker[AsyncSession]

# About as long as PostgreSQL takes to restart, and five times the one second
# a save used to be tried for. The outage's length is what these tests are about.
OUTAGE_SECONDS = 5


@asynccontextmanager
async def worker_behind_relay(
    settings: JobSettings,
) -> AsyncIterator[tuple[InterruptibleDatabase, JobSettings, Sessions]]:
    """The relay, and the settings and sessions a worker uses to reach the database through it."""
    async with interruptible_database(settings) as (database, relayed_settings):
        engine = create_database_engine(relayed_settings)
        try:
            yield database, relayed_settings, async_sessionmaker(engine, expire_on_commit=False)
        finally:
            await engine.dispose()


async def wait_for_a_refused_connection(database: InterruptibleDatabase) -> None:
    async def was_refused() -> bool:
        return database.refused_connections > 0

    await wait_until(was_refused)


async def test_a_result_finished_while_postgresql_is_away_is_saved_once_it_returns(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    """The fault: the save gave up after a second, the job stayed running, and its work ran again."""
    works: list[int] = []
    saves: list[int] = []

    async def save(session: AsyncSession) -> None:
        saves.append(1)

    job_id = await enqueue_noop_job(sessions)
    async with worker_behind_relay(job_settings) as (database, settings, worker_sessions):

        async def work(lease: Lease) -> SaveResult:
            works.append(1)
            database.cut()  # PostgreSQL goes away as the work finishes
            return save

        worker = asyncio.create_task(run_job(worker_sessions, settings, job_id, work))
        await wait_for_a_refused_connection(database)
        await asyncio.sleep(OUTAGE_SECONDS)
        database.restore()
        await asyncio.wait_for(worker, WAIT_TIMEOUT_SECONDS)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts, job.fencing_token) == (JobStatus.SUCCEEDED, 1, 1)
    assert (len(works), len(saves)) == (1, 1)


async def test_a_save_tried_again_after_the_job_was_taken_by_another_worker_writes_nothing(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    saves: list[int] = []

    async def save(session: AsyncSession) -> None:
        saves.append(1)

    job_id = await enqueue_noop_job(sessions)
    async with worker_behind_relay(job_settings) as (database, settings, worker_sessions):

        async def work(lease: Lease) -> SaveResult:
            database.cut()
            return save

        worker = asyncio.create_task(run_job(worker_sessions, settings, job_id, work))
        await wait_for_a_refused_connection(database)
        # While the first worker cannot reach the database, its lease expires
        # and a second worker takes the job.
        await age_lease(sessions, job_id)
        async with sessions.begin() as session:
            await reclaim_expired_leases(session, job_settings)
        await make_due(sessions, job_id)
        async with sessions.begin() as session:
            second_lease = await claim_job(session, job_id, job_settings)
        assert second_lease is not None
        database.restore()
        await asyncio.wait_for(worker, WAIT_TIMEOUT_SECONDS)

    assert saves == []
    job = await load_job(sessions, job_id)
    # The job is the second worker's; the first one's late save changed nothing.
    assert (job.status, job.attempts, job.fencing_token) == (JobStatus.RUNNING, 2, 2)
    assert job.last_error == "lease expired"


async def test_the_heartbeat_keeps_the_lease_while_a_save_is_tried_again(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    lease_when_the_work_ended: list[datetime | None] = []
    lease_when_saved: list[datetime | None] = []
    saves: list[int] = []

    async def save(session: AsyncSession) -> None:
        saves.append(1)
        if len(saves) < 4:  # three deadlocks: some seconds of retries, several heartbeats
            raise OperationalError("UPDATE videos ...", {}, DeadlockDetected("deadlock detected"))
        lease_when_saved.append((await load_job(sessions, job_id)).lease_expires_at)

    async def work(lease: Lease) -> SaveResult:
        lease_when_the_work_ended.append((await load_job(sessions, job_id)).lease_expires_at)
        return save

    job_id = await enqueue_noop_job(sessions)
    await run_job(sessions, job_settings, job_id, work)

    [ended], [saved] = lease_when_the_work_ended, lease_when_saved
    assert ended is not None and saved is not None
    assert saved > ended
    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED


async def test_a_claim_made_while_postgresql_is_away_is_tried_again_until_it_returns(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    """The fault: the failed claim dropped the message, and the job waited 15 minutes for another."""
    works: list[int] = []

    async def work(lease: Lease) -> None:
        works.append(1)

    job_id = await enqueue_noop_job(sessions)
    async with worker_behind_relay(job_settings) as (database, settings, worker_sessions):
        database.cut()
        worker = asyncio.create_task(run_job(worker_sessions, settings, job_id, work))
        await wait_for_a_refused_connection(database)
        database.restore()
        await asyncio.wait_for(worker, WAIT_TIMEOUT_SECONDS)

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.SUCCEEDED, 1)
    assert works == [1]


async def test_a_claim_is_given_up_after_a_few_tries_while_postgresql_stays_away(
    sessions: Sessions, job_settings: JobSettings
) -> None:
    async def must_not_run(lease: Lease) -> None:
        raise AssertionError("the job was never claimed")

    job_id = await enqueue_noop_job(sessions)
    async with worker_behind_relay(job_settings) as (database, settings, worker_sessions):
        database.cut()
        with pytest.raises(OperationalError):
            await asyncio.wait_for(
                run_job(worker_sessions, settings, job_id, must_not_run), WAIT_TIMEOUT_SECONDS
            )

    assert database.refused_connections == CLAIM_ATTEMPTS
    job = await load_job(sessions, job_id)
    # Untouched: the dispatcher sends its message again later.
    assert (job.status, job.attempts) == (JobStatus.QUEUED, 0)
