"""Starting a subscription's sync runs (FR-04): the run and its discovery job, written together.

Following a channel starts its initial sync: a run over the three local
calendar dates ending at that moment, and a discovery job for it, written in
the same transaction as the subscription. `sync_job.py` is the job's work.
"""

from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.channels.tables import Subscription, SyncRun, SyncTrigger
from n2watch.discovery.windows import initial_sync_window
from n2watch.jobs.service import enqueue_job
from n2watch.jobs.tables import JobStage


async def start_initial_sync(
    session: AsyncSession, subscription: Subscription, user_timezone: ZoneInfo
) -> None:
    """Queue the subscription's first sync, unless one is already queued or running.

    The window is frozen now: from local midnight two dates ago up to this
    transaction's start. Works in the caller's transaction.
    """
    job_id = await enqueue_job(session, JobStage.DISCOVERY, f"discovery:initial:{subscription.id}")
    if job_id is None:
        return  # the subscription's initial sync is already waiting or running
    run_start = await session.scalar(select(func.now()))
    assert run_start is not None
    window = initial_sync_window(run_start, user_timezone)
    session.add(
        SyncRun(
            user_id=subscription.user_id,
            channel_id=subscription.channel_id,
            subscription_id=subscription.id,
            job_id=job_id,
            trigger_type=SyncTrigger.INITIAL,
            window_start=window.start,
            window_end=window.end,
            started_at=run_start,
        )
    )
