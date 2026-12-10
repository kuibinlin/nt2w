"""The worker: receives job messages from Redis through Taskiq and runs each job under a lease.

A worker process runs the stages it is given (`serve_stages`);
`nt2w.worker_main` says which work each stage does and which process runs
it. Each stage has its own stream and its own limit on the jobs it runs at
once, so a worker never receives a job of a stage it does not run.

For each message the worker claims the job in PostgreSQL, does the work while
a heartbeat keeps the lease, and commits the outcome, with the work's result,
only while the lease is still its own. A save that PostgreSQL refuses for a
moment, during a restart, is tried again for as long as the lease may hold.
Taskiq acknowledges the message only after that commit, so if the worker
dies before committing, the message stays pending. A message for a job that
is finished, running elsewhere or not yet due is acknowledged and dropped:
the job's row, not the message, says when it must run again, and the
dispatcher sends a new message then.

On SIGTERM a worker takes no new jobs and gives back the ones it is running,
without using up their attempts (spec §19.9, AC-31): finishing them first
would take longer than Docker waits.
"""

import asyncio
import random
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine, Sequence
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from typing import Any

import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from taskiq import AsyncBroker
from taskiq.acks import AcknowledgeType
from taskiq.receiver import Receiver
from taskiq_redis import RedisStreamBroker

from nt2w.core.settings import JobSettings
from nt2w.jobs.broker import JOB_STREAM_PREFIX, RUN_JOB_TASK, create_broker, job_stream
from nt2w.jobs.lifecycle import ALIVE_EVERY_SECONDS, mark_alive
from nt2w.jobs.service import (
    JobPostponed,
    Lease,
    LeaseLost,
    claim_job,
    complete_job,
    extend_lease,
    fail_job,
    postpone_job,
    release_job,
    resend_job,
    retry_delay_seconds,
)

SaveResult = Callable[[AsyncSession], Awaitable[None]]
"""Writes a job's result. It runs in the transaction that marks the job
succeeded, after the lease was checked and the job's row locked, so a result is
saved only by the worker that still holds the job, and only with its success."""

Work = Callable[[Lease], Coroutine[Any, Any, SaveResult | None]]
"""What a job does; it returns what to save, or None when there is nothing to save.

Blocking work must run in a thread (`asyncio.to_thread`), so that it cannot
stop the heartbeat, which runs on the event loop (spec §19.9).

When the lease is lost or the worker is stopping, the work is cancelled, which
stops it at its next await. A thread is not stopped by that: it runs on, and
fencing keeps its writes out. Work that blocks for long sets a stop flag of its
own when it is cancelled and checks it as it goes (the transcription stage does)."""

# Jobs of one stage a worker process runs at the same time, unless the stage
# has a setting of its own (spec §17.3): the pipeline stages that use a model do.
MAX_CONCURRENT_JOBS = 10

# When PostgreSQL ends a worker's transaction for a passing reason (a restart,
# a lost connection, a deadlock), the transaction is tried again after a wait
# that doubles from about a second up to about eight, with jitter. Saving a
# result is tried for as long as the lease may hold (`_complete_while_lease_may_hold`).
DATABASE_RETRY_BASE_SECONDS = 1
DATABASE_RETRY_MAX_SECONDS = 8

# Tries at claiming a job while PostgreSQL is away: three waits, of 3.5 to 7
# seconds in all, about as long as a restart takes.
CLAIM_ATTEMPTS = 4

# Wait before reconnecting after Redis went away, so a long outage is not a busy loop.
RECONNECT_DELAY_SECONDS = 1

# How long a stopping worker waits for its jobs to be given back. Giving one back
# is one short transaction; Compose kills a job service 30 seconds after SIGTERM
# (`stop_grace_period` in compose.yaml).
SHUTDOWN_WAIT_SECONDS = 5

logger = structlog.stdlib.get_logger(__name__)


async def do_nothing(lease: Lease) -> SaveResult | None:
    """The work of a no-op job: none. The job is still claimed, leased and completed."""
    return None


@dataclass(frozen=True)
class StageWorker:
    """One stage a worker process runs: its work, and how many of its jobs may run at once."""

    stage: str
    work: Work
    concurrent_jobs: int = MAX_CONCURRENT_JOBS


class WorkerJobs:
    """The jobs this worker process is running: at most `limit` at once, across receiver restarts.

    Taskiq's receiver counts the jobs it started itself. When it is started
    again after Redis went away, the jobs the old one started keep running and
    the new one does not count them. This count is the process's own, so the
    limit holds across restarts and shutdown can wait for every job.
    """

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._free_slots = asyncio.Semaphore(limit)
        self._running: set[asyncio.Task[Any]] = set()

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        """Wait for a free slot and hold it while the block runs a job."""
        async with self._free_slots:
            task = asyncio.current_task()
            assert task is not None, "a slot is held by a task"
            self._running.add(task)
            try:
                yield
            finally:
                self._running.discard(task)

    async def wait_until_idle(self, timeout_seconds: float) -> None:
        """Wait until no job is running, or the timeout has passed."""
        if self._running:
            await asyncio.wait(set(self._running), timeout=timeout_seconds)


async def run_job(
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    job_id: uuid.UUID,
    work: Work,
    stop: asyncio.Event | None = None,
    *,
    stage: str | None = None,
) -> None:
    """Claim the job, do its work under a heartbeat, and save the outcome if the lease still holds.

    If `stop` is set while the work runs, the work is cancelled and the job
    given back without using up the attempt; if it is set already, the job is
    not claimed and its message is sent again for another worker. Given a
    `stage`, a job of another stage is not claimed: `work` is not its work.
    """
    log = logger.bind(job_id=str(job_id))
    if stop is not None and stop.is_set():
        async with sessions.begin() as session:
            await resend_job(session, job_id)
        log.info("job not claimed and its message sent again: the worker is stopping")
        return
    lease = await _claim_retrying_passing_errors(sessions, settings, job_id, stage, log)
    if lease is None:
        log.info(
            "job not claimed: finished, running elsewhere, not yet due, unknown or of another stage"
        )
        return
    log = log.bind(attempt=lease.attempt)

    # The heartbeat keeps the lease until the outcome is saved, not only while
    # the work runs: saving may wait for PostgreSQL to come back.
    beating = asyncio.create_task(_keep_lease(sessions, settings, lease))
    try:
        await _work_and_save_outcome(
            sessions, settings, lease, work, stop or asyncio.Event(), beating, log
        )
    finally:
        beating.cancel()
        await asyncio.gather(beating, return_exceptions=True)


async def _claim_retrying_passing_errors(
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    job_id: uuid.UUID,
    stage: str | None,
    log: structlog.stdlib.BoundLogger,
) -> Lease | None:
    """Claim the job, trying again for a few seconds while PostgreSQL is away.

    The message is acknowledged when `run_job` returns, so a claim given up
    during a database restart leaves the job waiting for the dispatcher to send
    it again (`NT2W_JOB_REDELIVERY_SECONDS`). A claim the database refuses (the
    job is running elsewhere, finished or not yet due) is an answer, not an
    error, and is not tried again.

    Raises:
        OperationalError: still failing after `CLAIM_ATTEMPTS` tries.
    """
    failures = 0
    while True:
        try:
            async with sessions.begin() as session:
                return await claim_job(session, job_id, settings, stage=stage)
        except OperationalError as error:  # a restart, a lost connection
            failures += 1
            if failures == CLAIM_ATTEMPTS:
                raise
            log.warning(
                "claiming the job failed; trying again",
                error_type=type(error.orig).__name__,
                failures=failures,
            )
            await asyncio.sleep(_database_retry_delay_seconds(failures))


async def _work_and_save_outcome(
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    lease: Lease,
    work: Work,
    stop: asyncio.Event,
    beating: asyncio.Task[None],
    log: structlog.stdlib.BoundLogger,
) -> None:
    """Do the claimed job's work until it ends, the lease is lost or the worker stops; save what follows."""
    working = asyncio.create_task(work(lease))
    stopping = asyncio.create_task(stop.wait())
    try:
        await asyncio.wait({working, beating, stopping}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        # The heartbeat ends only when the lease is lost, and then the work must
        # stop too; when the worker is stopping, the work stops as well.
        for task in (working, stopping):
            task.cancel()
        await asyncio.gather(working, stopping, return_exceptions=True)

    if working.cancelled():
        if stop.is_set():
            await _give_back(sessions, lease, log)
            return
        heartbeat_ended = beating.done() and not beating.cancelled()
        heartbeat_error = beating.exception() if heartbeat_ended else None
        if heartbeat_error is not None:
            log.error(
                "heartbeat crashed; work stopped, lease left to expire", exc_info=heartbeat_error
            )
        else:
            log.warning("job lost to another worker; its work was stopped and nothing saved")
        return

    error = working.exception()
    if isinstance(error, JobPostponed):
        await _postpone(sessions, settings, lease, error, log)
        return
    if error is not None:
        await _fail(sessions, settings, lease, error, log)
        return
    try:
        await _complete_while_lease_may_hold(sessions, settings, lease, working.result(), log)
    except LeaseLost:
        log.warning("job lost to another worker before its outcome was saved; outcome discarded")
        return
    # The isolation point for saving: a result that cannot be saved fails the attempt.
    except Exception as save_error:
        await _fail(sessions, settings, lease, save_error, log)
        return
    log.info("job succeeded")


async def _complete_while_lease_may_hold(
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    lease: Lease,
    save: SaveResult | None,
    log: structlog.stdlib.BoundLogger,
) -> None:
    """Complete the job, trying again while PostgreSQL is away or ends the transaction for a passing reason.

    The result is still in memory, and throwing it away means doing the work
    (a download and transcription, say) again (spec §17.3). So the save is
    tried until one lease term has passed since the work ended: the heartbeat
    keeps the lease meanwhile whenever PostgreSQL answers, and without a beat
    the lease has expired by then. Each try checks the lease again, so once
    another worker has taken the job, the try raises `LeaseLost` and saves nothing.

    Raises:
        OperationalError: still failing after a lease term; the job will run again.
        LeaseLost: another worker has taken the job.
    """
    clock = asyncio.get_running_loop()
    give_up_at = clock.time() + settings.job_lease_seconds
    failures = 0
    while True:
        try:
            await _complete(sessions, lease, save)
            return
        except OperationalError as error:  # a restart, a lost connection, a deadlock
            failures += 1
            seconds_left = give_up_at - clock.time()
            if seconds_left <= 0:
                log.error(
                    "saving the outcome failed for a whole lease term; giving up, "
                    "and the job's work will run again",
                    error_type=type(error.orig).__name__,
                    failures=failures,
                )
                raise
            log.warning(
                "saving the outcome failed; trying again",
                error_type=type(error.orig).__name__,
                failures=failures,
            )
            await asyncio.sleep(min(_database_retry_delay_seconds(failures), seconds_left))


def _database_retry_delay_seconds(failures: int) -> float:
    """The wait before trying a transaction again after `failures` failed tries."""
    return retry_delay_seconds(
        failures,
        base_seconds=DATABASE_RETRY_BASE_SECONDS,
        max_seconds=DATABASE_RETRY_MAX_SECONDS,
        jitter=random.random(),
    )


async def _complete(
    sessions: async_sessionmaker[AsyncSession], lease: Lease, save: SaveResult | None
) -> None:
    """Mark the job succeeded and save its result, in one transaction: both or neither."""
    async with sessions.begin() as session:
        await complete_job(session, lease)
        if save is not None:
            await save(session)


async def _fail(
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    lease: Lease,
    error: BaseException,
    log: structlog.stdlib.BoundLogger,
) -> None:
    """End the attempt in failure: retried later, or failed for good (`fail_job`)."""
    try:
        async with sessions.begin() as session:
            await fail_job(session, lease, error, settings)
    except LeaseLost:
        log.warning("job lost to another worker before its outcome was saved; outcome discarded")
        return
    log.warning("job attempt failed", error_type=type(error).__name__, exc_info=error)


async def _postpone(
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    lease: Lease,
    reason: JobPostponed,
    log: structlog.stdlib.BoundLogger,
) -> None:
    """Make the job wait without using up the attempt (`postpone_job`)."""
    try:
        async with sessions.begin() as session:
            await postpone_job(session, lease, reason, settings)
    except LeaseLost:
        log.warning("job lost to another worker before its outcome was saved; outcome discarded")
        return
    log.info("job postponed", reason=str(reason))


async def _give_back(
    sessions: async_sessionmaker[AsyncSession], lease: Lease, log: structlog.stdlib.BoundLogger
) -> None:
    """Return a job this stopping worker had not finished, without using up its attempt."""
    try:
        async with sessions.begin() as session:
            await release_job(session, lease)
    except LeaseLost:
        log.warning("worker stopping; its job had already been taken by another worker")
        return
    log.info("worker stopping; job given back to the queue")


async def _keep_lease(
    sessions: async_sessionmaker[AsyncSession], settings: JobSettings, lease: Lease
) -> None:
    """Extend the lease at every heartbeat; return only once it is lost."""
    while True:
        await asyncio.sleep(settings.job_heartbeat_seconds)
        try:
            async with sessions.begin() as session:
                still_held = await extend_lease(session, lease, settings)
        except (OSError, SQLAlchemyError) as error:
            # A missed beat is not a lost lease. Try again at the next one; if
            # the lease expires meanwhile, fencing keeps this worker's writes out.
            logger.warning(
                "heartbeat failed", job_id=str(lease.job_id), error_type=type(error).__name__
            )
            continue
        if not still_held:
            return


def register_job_task(
    broker: AsyncBroker,
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    stage: StageWorker,
    stop: asyncio.Event | None = None,
) -> WorkerJobs:
    """Give the broker the task that every job message names: run the job with the stage's work.

    Returns the running jobs, for the receiver's limit and for shutdown to wait on.
    """
    jobs = WorkerJobs(stage.concurrent_jobs)

    async def run_job_message(job_id: str) -> None:
        async with jobs.slot():
            await run_job(
                sessions, settings, uuid.UUID(job_id), stage.work, stop, stage=stage.stage
            )

    broker.register_task(run_job_message, task_name=RUN_JOB_TASK)
    return jobs


async def work_until_stopped(
    broker: AsyncBroker,
    sessions: async_sessionmaker[AsyncSession],
    settings: JobSettings,
    stage: StageWorker,
    stop: asyncio.Event,
) -> None:
    """Run the stage's jobs until `stop` is set, then wait while those still running give themselves back."""
    jobs = register_job_task(broker, sessions, settings, stage, stop)
    await receive_jobs(broker, stop, jobs)
    await jobs.wait_until_idle(SHUTDOWN_WAIT_SECONDS)


async def serve_stages(
    settings: JobSettings,
    sessions: async_sessionmaker[AsyncSession],
    stages: Sequence[StageWorker],
    stop: asyncio.Event,
    stream_prefix: str = JOB_STREAM_PREFIX,
) -> None:
    """Run each stage's jobs from its own stream until `stop` is set, and report the process alive.

    One broker and receiver per stage, so that a stage waiting for a free slot
    (one transcription at a time) never holds messages another stage could run.
    """
    brokers = [create_broker(settings, job_stream(stage.stage, stream_prefix)) for stage in stages]
    try:
        await asyncio.gather(
            *(
                work_until_stopped(broker, sessions, settings, stage, stop)
                for broker, stage in zip(brokers, stages, strict=True)
            ),
            _report_alive(brokers[0], stop),
        )
    finally:
        for broker in brokers:
            await broker.shutdown()


async def receive_jobs(broker: AsyncBroker, stop: asyncio.Event, jobs: WorkerJobs) -> None:
    """Run jobs from the stream until `stop` is set, at most as many at once as `jobs` allows.

    When Redis goes away, or comes back without its data and so without the
    consumer group, Taskiq's receiver fails. Start it again after a short wait:
    its start-up declares the consumer group anew. Any other failure is retried
    the same way, with its traceback in the log.
    """
    broker.is_worker_process = True
    while not stop.is_set():
        receiver = Receiver(
            broker,
            max_async_tasks=jobs.limit,
            # Acknowledge once the task has returned, that is after run_job
            # committed the outcome (there is no result backend to wait for).
            ack_type=AcknowledgeType.WHEN_SAVED,
            run_startup=True,
        )
        try:
            await receiver.listen(stop)
        except Exception:  # the isolation point: log, then start the receiver again
            logger.exception("receiving jobs failed; starting again")
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), RECONNECT_DELAY_SECONDS)


async def _report_alive(broker: RedisStreamBroker, stop: asyncio.Event) -> None:
    """Touch the liveness file while Redis answers, for Docker's health check."""
    while not stop.is_set():
        try:
            async with Redis(connection_pool=broker.connection_pool) as redis:
                await redis.ping()
            mark_alive()
        except RedisError:
            pass  # not alive: the file grows old and the health check says so
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), ALIVE_EVERY_SECONDS)
