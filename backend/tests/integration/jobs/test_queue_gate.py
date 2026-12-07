"""The queue reliability gate (spec §17.3, §17.8, §18.3; WI-008): outbox → Redis stream → worker.

Each test runs the real dispatcher pass and Taskiq workers against real
PostgreSQL and Redis, and breaks something on the way: a duplicate message, a
worker killed before or after it commits, Redis losing its data.
"""

import asyncio
import subprocess
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from testcontainers.community.redis import RedisContainer

from n2watch.core.settings import JobSettings
from n2watch.jobs.broker import CONSUMER_GROUP, create_broker, create_publisher, publish_job
from n2watch.jobs.dispatcher import dispatch_once, publish_due_events
from n2watch.jobs.service import Lease
from n2watch.jobs.tables import JobStatus
from tests.integration.conftest import compose_image, redis_address
from tests.integration.jobs.conftest import job_settings_for
from tests.integration.jobs.harness import (
    age_lease,
    age_publication,
    enqueue_noop_job,
    load_job,
    load_outbox_event,
    pending_message_count,
    running_worker,
    stream_length,
    wait_for_status,
    wait_until,
)

Sessions = async_sessionmaker[AsyncSession]

CRASHING_WORKER = Path(__file__).with_name("crashing_worker.py")
# Far longer than any redelivery setting: the broker hands such a message to another worker.
ABANDONED_FOR_MS = 10**9


class CountingWork:
    def __init__(self) -> None:
        self.runs = 0

    async def __call__(self, lease: Lease) -> None:
        self.runs += 1


async def _dispatch(sessions: Sessions, settings: JobSettings, stream_prefix: str) -> None:
    broker = create_publisher(settings)
    try:
        await dispatch_once(sessions, broker, settings, stream_prefix)
    finally:
        await broker.shutdown()


@contextmanager
def _crashing_worker(
    settings: JobSettings, stream: str, moment: str, log_file: Path
) -> Iterator[subprocess.Popen[bytes]]:
    """A worker in a child process that stops at `moment` (see crashing_worker.py)."""
    with log_file.open("wb") as log:
        child = subprocess.Popen(
            [
                sys.executable,
                str(CRASHING_WORKER),
                settings.database_url.get_secret_value(),
                settings.redis_url.get_secret_value(),
                stream,
                moment,
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            yield child
        finally:
            child.kill()
            child.wait()


async def test_gate_a_job_goes_from_the_outbox_through_redis_to_a_worker_and_succeeds_once(
    sessions: Sessions, job_settings: JobSettings, stream: str, stream_prefix: str, redis: Redis
) -> None:
    work = CountingWork()
    job_id = await enqueue_noop_job(sessions)

    async with running_worker(job_settings, sessions, stream, work):
        job = await wait_for_status(
            sessions, job_id, JobStatus.SUCCEEDED, dispatch=(job_settings, stream_prefix)
        )
        await wait_until(lambda: _no_pending(redis, stream))

    assert (work.runs, job.attempts, job.fencing_token) == (1, 1, 1)
    assert job.finished_at is not None and job.last_error is None
    assert (await load_outbox_event(sessions, job_id)).published_at is not None


async def test_gate_one_job_published_three_times_to_two_workers_runs_once_and_all_are_acknowledged(
    sessions: Sessions, job_settings: JobSettings, stream: str, redis: Redis
) -> None:
    # Which worker reads which copy is up to Redis. Two claims racing on one row
    # are proven in test_job_lifecycle.py (C2), and a copy arriving while the
    # job runs in the next test.
    work = CountingWork()
    job_id = await enqueue_noop_job(sessions)
    publisher = create_broker(job_settings, stream)
    for _ in range(3):
        await publish_job(publisher, job_id, stream)
    await publisher.shutdown()

    async with (
        running_worker(job_settings, sessions, stream, work),
        running_worker(job_settings, sessions, stream, work),
    ):
        job = await wait_for_status(sessions, job_id, JobStatus.SUCCEEDED)
        await wait_until(lambda: _all_read_and_acknowledged(redis, stream, 3))

    assert (work.runs, job.attempts) == (1, 1)


async def test_gate_a_duplicate_arriving_while_the_job_runs_is_acknowledged_and_dropped(
    sessions: Sessions, job_settings: JobSettings, stream: str, stream_prefix: str, redis: Redis
) -> None:
    runs = 0
    may_finish = asyncio.Event()

    async def blocking_work(lease: Lease) -> None:
        nonlocal runs
        runs += 1
        await may_finish.wait()

    job_id = await enqueue_noop_job(sessions)
    async with running_worker(job_settings, sessions, stream, blocking_work):
        await _dispatch(sessions, job_settings, stream_prefix)
        await wait_for_status(sessions, job_id, JobStatus.RUNNING)
        publisher = create_broker(job_settings, stream)
        await publish_job(publisher, job_id, stream)
        await publisher.shutdown()

        # The duplicate has been read and acknowledged; only the running job's message is open.
        await wait_until(lambda: _read_with_pending(redis, stream, read=2, pending=1))
        may_finish.set()
        job = await wait_for_status(sessions, job_id, JobStatus.SUCCEEDED)
        await wait_until(lambda: _no_pending(redis, stream))

    assert (runs, job.attempts) == (1, 1)


async def test_gate_a_worker_takes_from_the_stream_only_the_message_it_starts(
    job_settings: JobSettings, stream: str, redis: Redis
) -> None:
    # A message a worker has read but not started is stranded until the
    # redelivery interval if that worker restarts or dies.
    publisher = create_broker(job_settings, stream)
    for _ in range(3):
        await publish_job(publisher, uuid.uuid4(), stream)
    await publisher.shutdown()

    worker = create_broker(job_settings, stream)
    await worker.startup()
    messages = worker.listen()
    try:
        await anext(messages)
        assert await pending_message_count(redis, stream) == 1
    finally:
        await messages.aclose()
        await worker.shutdown()


async def test_gate_crash_before_commit_the_job_is_reclaimed_and_finished_on_the_next_attempt(
    sessions: Sessions,
    job_settings: JobSettings,
    stream: str,
    stream_prefix: str,
    redis: Redis,
    tmp_path: Path,
) -> None:
    job_id = await enqueue_noop_job(sessions)

    with _crashing_worker(job_settings, stream, "during-work", tmp_path / "worker.log") as child:
        await _dispatch(sessions, job_settings, stream_prefix)
        await wait_for_status(sessions, job_id, JobStatus.RUNNING)
        child.kill()
        child.wait()

    # Taskiq did not acknowledge a message whose job never finished.
    assert await pending_message_count(redis, stream) == 1
    crashed = await load_job(sessions, job_id)
    assert (crashed.status, crashed.attempts) == (JobStatus.RUNNING, 1)

    await age_lease(sessions, job_id)
    async with running_worker(job_settings, sessions, stream):
        job = await wait_for_status(
            sessions, job_id, JobStatus.SUCCEEDED, dispatch=(job_settings, stream_prefix)
        )

    assert (job.attempts, job.fencing_token) == (2, 2)
    assert job.last_error is None  # success clears the note the reclaim left


async def test_gate_crash_after_commit_the_redelivered_message_is_a_no_op(
    sessions: Sessions,
    job_settings: JobSettings,
    stream: str,
    stream_prefix: str,
    redis: Redis,
    tmp_path: Path,
) -> None:
    work = CountingWork()
    job_id = await enqueue_noop_job(sessions)

    with _crashing_worker(job_settings, stream, "before-ack", tmp_path / "worker.log") as child:
        await _dispatch(sessions, job_settings, stream_prefix)
        await wait_for_status(sessions, job_id, JobStatus.SUCCEEDED)
        child.kill()
        child.wait()

    assert await pending_message_count(redis, stream) == 1
    # The broker gives a message to another worker once it has gone unanswered
    # for the redelivery interval; age it instead of waiting.
    [abandoned] = await redis.xpending_range(stream, CONSUMER_GROUP, "-", "+", count=10)
    await redis.xclaim(
        stream,
        CONSUMER_GROUP,
        "crashed-worker",
        min_idle_time=0,
        message_ids=[abandoned["message_id"]],
        idle=ABANDONED_FOR_MS,
    )

    async with running_worker(job_settings, sessions, stream, work):
        # taskiq-redis looks for abandoned messages only after a read that
        # returned new ones, so give it one.
        nudge_id = await enqueue_noop_job(sessions)
        await wait_for_status(
            sessions, nudge_id, JobStatus.SUCCEEDED, dispatch=(job_settings, stream_prefix)
        )
        await wait_until(lambda: _no_pending(redis, stream))

    job = await load_job(sessions, job_id)
    assert (job.status, job.attempts) == (JobStatus.SUCCEEDED, 1)
    assert work.runs == 1  # the nudge only


async def test_gate_broker_loss_jobs_lost_with_redis_are_replayed_from_the_outbox(
    sessions: Sessions, migrated_database_url: str, stream: str, stream_prefix: str
) -> None:
    # This test empties Redis, so it has a Redis of its own.
    with RedisContainer(compose_image("redis")) as own_redis:
        settings = job_settings_for(migrated_database_url, redis_address(own_redis))
        redis = Redis.from_url(settings.redis_url.get_secret_value())

        # A job is published while no worker runs, then Redis loses everything.
        lost_id = await enqueue_noop_job(sessions)
        await _dispatch(sessions, settings, stream_prefix)
        assert await stream_length(redis, stream) == 1
        await redis.flushall()

        async with running_worker(settings, sessions, stream):
            # A job published after the loss runs.
            after_loss_id = await enqueue_noop_job(sessions)
            await wait_for_status(
                sessions, after_loss_id, JobStatus.SUCCEEDED, dispatch=(settings, stream_prefix)
            )

            # The lost one is still queued; once its message has gone unanswered
            # for the redelivery interval, the dispatcher sends it again.
            assert (await load_job(sessions, lost_id)).status == JobStatus.QUEUED
            await age_publication(sessions, lost_id)
            lost = await wait_for_status(
                sessions, lost_id, JobStatus.SUCCEEDED, dispatch=(settings, stream_prefix)
            )

            # Redis loses its data and every connection while the worker listens:
            # the worker must declare its consumer group again, reading from the start.
            await redis.flushall()
            await redis.client_kill_filter(_type="normal")
            after_restart_id = await enqueue_noop_job(sessions)
            after_restart = await wait_for_status(
                sessions, after_restart_id, JobStatus.SUCCEEDED, dispatch=(settings, stream_prefix)
            )

        await redis.aclose()

    assert (lost.attempts, after_restart.attempts) == (1, 1)


async def test_gate_while_redis_cannot_be_reached_the_outbox_keeps_the_event(
    sessions: Sessions, job_settings: JobSettings, stream: str, stream_prefix: str, redis: Redis
) -> None:
    job_id = await enqueue_noop_job(sessions)
    nowhere = job_settings.model_copy(update={"redis_url": SecretStr("redis://127.0.0.1:1/0")})

    unreachable = create_broker(nowhere, stream)
    try:
        assert await publish_due_events(sessions, unreachable, stream_prefix) == 0
    finally:
        await unreachable.shutdown()
    assert (await load_outbox_event(sessions, job_id)).published_at is None

    reachable = create_broker(job_settings, stream)
    try:
        assert await publish_due_events(sessions, reachable, stream_prefix) == 1
    finally:
        await reachable.shutdown()
    assert (await load_outbox_event(sessions, job_id)).published_at is not None
    assert await stream_length(redis, stream) == 1


async def _no_pending(redis: Redis, stream: str) -> bool:
    return await pending_message_count(redis, stream) == 0


async def _read_with_pending(redis: Redis, stream: str, *, read: int, pending: int) -> bool:
    [group] = await redis.xinfo_groups(stream)
    return bool(group["entries-read"] == read and group["pending"] == pending)


async def _all_read_and_acknowledged(redis: Redis, stream: str, messages: int) -> bool:
    return await _read_with_pending(redis, stream, read=messages, pending=0)
