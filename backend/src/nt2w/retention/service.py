"""Purging shared content no one follows any more: for administrators only (FR-02, ADR-0019).

Nothing is deleted automatically. A channel no subscription row refers to,
enabled or paused, is unreferenced; an administrator lists such channels and
purges one, with its videos, transcripts, summaries, notification
deliveries, jobs and sync runs, in one transaction.

A purge must be safe against what runs at the same moment, so it takes its
locks in this order:

1. The channel's jobs (`FOR UPDATE`). A worker saving a job's outcome locks
   its job's row first and the rows its result writes after, so taking the
   jobs first means a purge and a saving worker take turns rather than
   deadlock. A worker that held a purged job finds it gone: its heartbeat
   stops the work, and `complete_job` raises `LeaseLost` before anything is
   written (`jobs/worker.py`), so no row comes back.
2. The channel's row (`FOR UPDATE`). Following a channel upserts that row
   (`channels/service.py`), so a follow and a purge take turns too.
3. The check that no subscription refers to the channel, in a statement of
   its own: in PostgreSQL's READ COMMITTED each statement sees what was
   committed before it began, so it sees a follow that committed while this
   transaction waited for the lock. A follow that waited instead finds the row
   deleted when the purge commits, and its `INSERT … ON CONFLICT` makes a new
   channel with a first sync of its own.
4. The channel's jobs again, which now include any a worker it waited for
   committed. Nothing can add more: every new job of a channel comes from a
   job or a follow of that channel, and the purge holds both.

Rows of several features' tables are deleted here because only one
transaction can delete them all safely; no feature's service could.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.selectable import Exists

from nt2w.accounts.administration import NotPermitted, require_administrator
from nt2w.accounts.audit import record_audit_event
from nt2w.accounts.tables import AuditAction, User, UserRole, UserStatus
from nt2w.channels.links import channel_url
from nt2w.channels.tables import Channel, Subscription, SyncRequest, SyncRun
from nt2w.jobs.tables import ProcessingJob
from nt2w.videos.tables import Video


class ChannelNotFound(Exception):
    pass


class ChannelFollowed(Exception):
    """Someone follows the channel, or has paused it: it is not purged."""


@dataclass(frozen=True)
class UnreferencedChannel:
    id: uuid.UUID
    youtube_channel_id: str
    youtube_url: str
    """The channel's page on YouTube, where an administrator checks which channel it is."""
    name: str | None
    video_count: int
    last_followed_at: datetime | None
    """When its last follower removed their subscription."""


async def list_unreferenced_channels(
    session: AsyncSession, administrator: User
) -> list[UnreferencedChannel]:
    """The channels no subscription refers to, those no one has followed for longest first."""
    require_administrator(administrator)
    video_count = select(func.count()).where(Video.channel_id == Channel.id).scalar_subquery()
    async with session.begin():
        rows = await session.execute(
            select(Channel, video_count)
            .where(~_is_referenced(Channel.id))
            .order_by(Channel.last_followed_at.asc().nulls_first(), Channel.id)
        )
        return [
            UnreferencedChannel(
                id=channel.id,
                youtube_channel_id=channel.youtube_channel_id,
                youtube_url=channel_url(channel.youtube_channel_id),
                name=channel.name,
                video_count=count,
                last_followed_at=channel.last_followed_at,
            )
            for channel, count in rows
        ]


async def purge_channel(session: AsyncSession, administrator: User, channel_id: uuid.UUID) -> None:
    """Delete an unreferenced channel and everything that hangs off it, and audit it.

    Raises:
        NotPermitted: the person acting is not, or no longer, an active administrator.
        ChannelNotFound: there is no such channel.
        ChannelFollowed: a subscription refers to the channel.
    """
    async with session.begin():
        await _check_administrator_again(session, administrator)
        # Locks in the order the module docstring explains: the jobs, the channel, then the check.
        videos = select(Video.id).where(Video.channel_id == channel_id)
        runs = select(SyncRun.job_id).where(SyncRun.channel_id == channel_id)
        lock_jobs = (
            select(ProcessingJob.id)
            .where(or_(ProcessingJob.video_id.in_(videos), ProcessingJob.id.in_(runs)))
            .order_by(ProcessingJob.id)
            .with_for_update()
        )
        await session.scalars(lock_jobs)

        channel = await session.scalar(
            select(Channel).where(Channel.id == channel_id).with_for_update()
        )
        if channel is None:
            raise ChannelNotFound
        if await session.scalar(select(_is_referenced(channel_id))):
            raise ChannelFollowed

        # Again, now that nothing can add to them: a worker this purge waited
        # for may have committed new jobs (a summary after a transcript), which
        # the first statement, begun before the wait, could not see.
        job_ids = list(await session.scalars(lock_jobs))

        # Deliveries, segments and summaries go with their videos (ON DELETE CASCADE).
        deleted_videos = await session.scalars(
            delete(Video).where(Video.channel_id == channel_id).returning(Video.id)
        )
        video_count = len(deleted_videos.all())
        request_ids = set(
            await session.scalars(
                delete(SyncRun)
                .where(SyncRun.channel_id == channel_id)
                .returning(SyncRun.request_id)
            )
        )
        await session.execute(
            delete(SyncRequest).where(
                SyncRequest.id.in_(request_ids),
                ~exists().where(SyncRun.request_id == SyncRequest.id),
            )
        )
        # Outbox events go with their jobs (ON DELETE CASCADE).
        await session.execute(delete(ProcessingJob).where(ProcessingJob.id.in_(job_ids)))
        await session.execute(delete(Channel).where(Channel.id == channel_id))
        record_audit_event(
            session,
            administrator,
            AuditAction.CHANNEL_PURGED,
            channel_id,
            {
                "youtube_channel_id": channel.youtube_channel_id,
                "name": channel.name or "",
                "videos": str(video_count),
            },
        )


def _is_referenced(channel_id: uuid.UUID | InstrumentedAttribute[uuid.UUID]) -> Exists:
    """Whether any subscription, enabled or paused, refers to the channel."""
    return exists().where(Subscription.channel_id == channel_id)


async def _check_administrator_again(session: AsyncSession, administrator: User) -> None:
    """Read the administrator's rights again, and keep them unchanged until the purge commits.

    They were read when the request began; another administrator may have
    taken them away since, and may not do so while the purge runs.
    """
    rights = (
        await session.execute(
            select(User.role, User.status)
            .where(User.id == administrator.id)
            .with_for_update(read=True)
        )
    ).one_or_none()
    if rights is None or rights.role != UserRole.ADMIN or rights.status != UserStatus.ACTIVE:
        raise NotPermitted
