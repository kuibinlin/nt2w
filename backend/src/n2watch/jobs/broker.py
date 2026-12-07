"""The Redis streams that carry job messages, through Taskiq's RedisStreamBroker (OD-05, ADR-0005).

A message is a job's ID and nothing else. Redis only wakes a worker; the job's
row in PostgreSQL decides whether it runs. So Redis may lose, repeat or
redeliver a message: the job is delayed, never run twice at once and never lost.

Each job stage has a stream of its own (spec §18.3, ADR-0013), so that a
worker reads only the jobs it can run, and a slow stage never holds up another.
"""

import uuid

from taskiq import AsyncBroker
from taskiq.kicker import AsyncKicker
from taskiq_redis import RedisStreamBroker

from n2watch.core.settings import JobSettings

JOB_STREAM_PREFIX = "n2watch:jobs"
CONSUMER_GROUP = "n2watch-workers"
RUN_JOB_TASK = "n2watch.run_job"

# Longer than the 2-second block of the worker's stream read, short enough that
# a Redis that stopped answering does not hold up the dispatcher's transaction.
REDIS_TIMEOUT_SECONDS = 5


def job_stream(stage: str, prefix: str = JOB_STREAM_PREFIX) -> str:
    """The stream that carries the messages of one stage's jobs (tests give each their own prefix)."""
    return f"{prefix}:{stage}"


def create_broker(settings: JobSettings, stream: str) -> RedisStreamBroker:
    """A broker that reads from `stream`, and publishes to whichever stream `publish_job` is given."""
    return RedisStreamBroker(
        url=settings.redis_url.get_secret_value(),
        queue_name=stream,
        consumer_group_name=CONSUMER_GROUP,
        # Read from the start of the stream when the group is created. Taskiq's
        # default, "$", skips every message published before the group exists,
        # which after Redis has lost its data is every message sent since.
        consumer_id="0",
        # A message delivered to a worker that never acknowledged it (it died) is
        # handed to another worker after this long.
        idle_timeout=settings.job_redelivery_seconds * 1000,
        # Messages of a stage nobody reads pile up, one per job per redelivery
        # interval; Redis refuses every write once full. Trimming drops the
        # oldest, which PostgreSQL's outbox sends again (ADR-0013). Approximate
        # trimming (MAXLEN ~) is cheap: Redis drops whole blocks of entries.
        maxlen=settings.job_stream_max_messages,
        approximate=True,
        # Take one message at a time, new or handed over, and only when the worker
        # can start it. Taskiq's default of 100 would hold messages this worker
        # has not started, stranded for the redelivery interval if it restarts.
        xread_count=1,
        unacknowledged_batch_size=1,
        socket_timeout=REDIS_TIMEOUT_SECONDS,
        socket_connect_timeout=REDIS_TIMEOUT_SECONDS,
    )


def create_publisher(settings: JobSettings) -> RedisStreamBroker:
    """A broker that only publishes, as the dispatcher's does: each message names its own stream."""
    # The stream it would read is never read: `publish_job` labels every message.
    return create_broker(settings, JOB_STREAM_PREFIX)


async def publish_job(broker: AsyncBroker, job_id: uuid.UUID, stream: str) -> None:
    """Add a message for the job to `stream`. Raises SendTaskError if Redis does not take it."""
    # RedisStreamBroker adds a message to the stream its `queue_name` label names.
    kicker: AsyncKicker[[str], None] = AsyncKicker(
        RUN_JOB_TASK, broker, labels={"queue_name": stream}
    )
    await kicker.kiq(str(job_id))
