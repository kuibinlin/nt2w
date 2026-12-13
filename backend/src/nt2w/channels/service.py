"""Following channels: the rules, with no HTTP in them (FR-02, FR-03).

Channels are shared and written once, however many people follow them.
Subscriptions are private: every query that reads or changes one has the
user's ID in its WHERE clause, so that another user's subscription is
indistinguishable from one that does not exist. Each function owns its
transactions; YouTube is asked before any transaction begins. A new
subscription's initial sync is queued in the transaction that creates it.

`video_is_visible_to` is the access rule over shared content (FR-02): every
query, in any feature, that returns videos or anything about them puts it in
its WHERE clause.
"""

import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, delete, func, or_, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import QueryableAttribute, aliased, joinedload, with_expression

from nt2w.accounts.tables import User, UserStatus
from nt2w.channels.links import ChannelPage, parse_channel_link
from nt2w.channels.sync import start_initial_sync
from nt2w.channels.tables import (
    Channel,
    Subscription,
    SyncRequest,
    SyncRun,
    SyncStatus,
    SyncTrigger,
)
from nt2w.channels.youtube import ChannelResolver, FoundChannel
from nt2w.core.pagination import ListPosition
from nt2w.jobs.tables import JobStatus, ProcessingJob


class AlreadySubscribed(Exception):
    """The user already follows this channel."""


class SubscriptionNotFound(Exception):
    """No subscription of this user has that ID: it does not exist, or it is someone else's."""


class ChannelLimitReached(Exception):
    """The user already follows as many channels as one user may (ADR-0020)."""

    def __init__(self, channel_limit: int) -> None:
        super().__init__(f"a user may follow at most {channel_limit} channels")
        self.channel_limit = channel_limit


class TooManyFollows(Exception):
    """The user followed (or resumed) as many channels in the last hour as one user may (ADR-0020)."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(f"try again in {retry_after_seconds} seconds")
        self.retry_after_seconds = retry_after_seconds


FOLLOW_LIMIT_PERIOD = timedelta(hours=1)

_latest_initial_run = aliased(SyncRun)
_LATEST_FIRST_SYNC_RUN_ID = (
    select(_latest_initial_run.id)
    .join(SyncRequest, SyncRequest.id == _latest_initial_run.request_id)
    .where(
        _latest_initial_run.subscription_id == Subscription.id,
        SyncRequest.trigger_type == SyncTrigger.INITIAL,
    )
    .order_by(_latest_initial_run.started_at.desc())
    .limit(1)
    .correlate(Subscription)
    .scalar_subquery()
)

# The latest first sync ended without success: its job has finished, and
# either the job failed (which includes a run a killed worker left pending) or
# the run did (a worker stopped after marking it gives its job back, and the
# next attempt, with nothing left to do, succeeds). The Schedule page reads a
# run the same way (`scheduling.progress`). A failed first sync is tried again
# at the user's next scheduled check; until then nothing is.
_FIRST_SYNC_FAILED = and_(
    Subscription.enabled,
    Subscription.initial_sync_completed_at.is_(None),
    select(SyncRun.id)
    .join(ProcessingJob, ProcessingJob.id == SyncRun.job_id)
    .where(
        SyncRun.id == _LATEST_FIRST_SYNC_RUN_ID,
        ProcessingJob.status.in_((JobStatus.SUCCEEDED, JobStatus.FAILED)),
        or_(ProcessingJob.status == JobStatus.FAILED, SyncRun.status == SyncStatus.FAILED),
    )
    .exists(),
)


def video_is_visible_to(
    user_id: uuid.UUID, video_channel_id: QueryableAttribute[uuid.UUID]
) -> ColumnElement[bool]:
    """The access rule (FR-02, OD-08): true for a video the user may see.

    A user sees a video while they follow its channel with an enabled
    subscription and their account is active. Pausing or removing the
    subscription hides every video of the channel, including those already
    read; resuming shows them again. When the video was published does not
    matter: shared content is reused for whoever follows it.

    Put it in the WHERE clause of the query that reads what is returned, so
    that nothing is filtered after the fact and counts and pages hold only
    what the user may see. `video_channel_id` is the channel column of the
    video row that query reads, named explicitly so that the rule cannot
    attach itself to some other copy of `videos`:
    `select(Video).where(video_is_visible_to(user.id, Video.channel_id))`.
    A query that starts from transcript segments joins `videos` first.
    """
    channels_the_user_follows = (
        select(Subscription.channel_id)
        .join(User, User.id == Subscription.user_id)
        .where(
            Subscription.user_id == user_id,
            Subscription.enabled,
            User.status == UserStatus.ACTIVE,
        )
    )
    return video_channel_id.in_(channels_the_user_follows)


async def follow_channel(
    session: AsyncSession,
    resolver: ChannelResolver,
    user_id: uuid.UUID,
    link: str,
    user_timezone: ZoneInfo,
    *,
    channel_limit: int,
    follows_per_hour: int,
) -> Subscription:
    """Subscribe the user to the channel that the pasted text names, and queue its initial sync.

    A user may follow at most `channel_limit` channels, paused ones included,
    and start following at most `follows_per_hour` in an hour.

    Raises:
        InvalidChannelLink: the text is not a channel ID, a handle or a channel link.
        ChannelNotFound: YouTube has no channel at the page the text names.
        YouTubeUnavailable: YouTube could not be asked.
        AlreadySubscribed: the user follows this channel already.
        ChannelLimitReached: the user follows `channel_limit` channels already.
        TooManyFollows: the user started following `follows_per_hour` channels in the last hour.
    """
    reference = parse_channel_link(link)
    if isinstance(reference, ChannelPage):
        found = await resolver.resolve(reference)
    else:
        found = FoundChannel(youtube_channel_id=reference, name=None)

    async with session.begin():
        # One follow of this user's at a time, so that two at once cannot both
        # take the last place. FOR NO KEY UPDATE, so that rows referring to the
        # user, such as a new session at sign-in, are not held up by it.
        await session.execute(
            select(User.id).where(User.id == user_id).with_for_update(key_share=True)
        )
        channel_id = await _save_channel(session, found)
        subscription_id = await session.scalar(
            insert(Subscription)
            .values(user_id=user_id, channel_id=channel_id)
            .on_conflict_do_nothing(index_elements=[Subscription.user_id, Subscription.channel_id])
            .returning(Subscription.id)
        )
        if subscription_id is None:
            raise AlreadySubscribed
        # Both limits are checked after the insert, so that following a channel
        # twice is answered as such even at a limit; a refusal undoes the
        # insert. The quota first: waiting would not free a place.
        followed = (
            await session.execute(select(func.count()).where(Subscription.user_id == user_id))
        ).scalar_one()
        if followed > channel_limit:
            raise ChannelLimitReached(channel_limit)
        await _check_hourly_follows(session, user_id, follows_per_hour)
        subscription = await _subscription(session, user_id, subscription_id)
        await start_initial_sync(session, subscription, user_timezone)
    return subscription


async def _check_hourly_follows(
    session: AsyncSession, user_id: uuid.UUID, follows_per_hour: int
) -> None:
    # Counted from the initial syncs, which outlive a removed subscription, so
    # that removing a channel and following it again does not reset the count.
    # Resuming a channel whose first sync never finished starts one too, and
    # asks YouTube as a follow does, so it counts.
    now = (await session.execute(select(func.now()))).scalar_one()
    recent = list(
        await session.scalars(
            select(SyncRequest.created_at)
            .where(
                SyncRequest.user_id == user_id,
                SyncRequest.trigger_type == SyncTrigger.INITIAL,
                SyncRequest.created_at > now - FOLLOW_LIMIT_PERIOD,
            )
            .order_by(SyncRequest.created_at)
        )
    )
    if len(recent) >= follows_per_hour:
        # Free again once the oldest of them is an hour old.
        oldest_counted = recent[-follows_per_hour]
        wait = oldest_counted + FOLLOW_LIMIT_PERIOD - now
        raise TooManyFollows(max(1, int(wait.total_seconds()) + 1))


async def list_subscriptions(
    session: AsyncSession, user_id: uuid.UUID, limit: int, after: ListPosition | None
) -> list[Subscription]:
    """The user's subscriptions, newest first, starting after a position in that order."""
    statement = (
        select(Subscription)
        .options(
            joinedload(Subscription.channel),
            with_expression(Subscription.first_sync_failed, _FIRST_SYNC_FAILED),
        )
        .where(Subscription.user_id == user_id)
        .order_by(Subscription.created_at.desc(), Subscription.id.desc())
        .limit(limit)
    )
    if after is not None:
        statement = statement.where(
            tuple_(Subscription.created_at, Subscription.id) < (after.time, after.id)
        )
    async with session.begin():
        return list(await session.scalars(statement))


async def set_subscription_enabled(
    session: AsyncSession,
    user_id: uuid.UUID,
    subscription_id: uuid.UUID,
    enabled: bool,
    user_timezone: ZoneInfo,
    *,
    follows_per_hour: int,
) -> Subscription:
    """Pause (False) or resume (True) one of the user's subscriptions.

    Resuming a paused subscription whose first sync never finished (it was
    paused first, or its run failed) starts the first sync again, from now
    (FR-04), and so counts against the hourly follow limit, as following
    does. Only a change from paused starts one: saying "enabled" again to an
    enabled subscription queues no work on YouTube.

    Raises:
        SubscriptionNotFound: the user has no subscription with that ID.
        TooManyFollows: resuming would start a first sync past the hourly limit.
    """
    async with session.begin():
        # The lock a follow takes, so that resuming at the last place under the
        # hourly limit and following at once cannot both take it.
        await session.execute(
            select(User.id).where(User.id == user_id).with_for_update(key_share=True)
        )
        subscription = await _subscription(session, user_id, subscription_id)
        resumed = enabled and not subscription.enabled
        subscription.enabled = enabled
        if resumed and subscription.initial_sync_completed_at is None:
            await _check_hourly_follows(session, user_id, follows_per_hour)
            await start_initial_sync(session, subscription, user_timezone)
        return await _subscription(session, user_id, subscription_id)


async def restart_failed_first_sync(
    session: AsyncSession,
    user_id: uuid.UUID,
    subscription_id: uuid.UUID,
    user_timezone: ZoneInfo,
    *,
    follows_per_hour: int,
) -> Subscription:
    """Start the subscription's first sync again if it failed (UX-098); otherwise change nothing.

    A first sync waiting, running or finished, or a paused subscription, is
    left as it is. A restart asks YouTube as a follow does, so it counts
    against the same hourly limit.

    Raises:
        SubscriptionNotFound: the user has no subscription with that ID.
        TooManyFollows: `follows_per_hour` first syncs were started in the last hour.
    """
    async with session.begin():
        # The lock a follow takes, so that a restart and a follow at once
        # cannot both take the last place under the hourly limit, and a second
        # restart sees the first sync the first one started.
        await session.execute(
            select(User.id).where(User.id == user_id).with_for_update(key_share=True)
        )
        subscription = await _subscription(session, user_id, subscription_id)
        if not subscription.first_sync_failed:
            return subscription
        await _check_hourly_follows(session, user_id, follows_per_hour)
        await start_initial_sync(session, subscription, user_timezone)
        return await _subscription(session, user_id, subscription_id)


async def remove_subscription(
    session: AsyncSession, user_id: uuid.UUID, subscription_id: uuid.UUID
) -> None:
    """Stop following a channel. The channel itself stays: others may follow it.

    The channel records when it was last followed, which an administrator
    weighs once nobody follows it (ADR-0019).

    Raises:
        SubscriptionNotFound: the user has no subscription with that ID.
    """
    async with session.begin():
        channel_id = await session.scalar(
            delete(Subscription)
            .where(Subscription.id == subscription_id, Subscription.user_id == user_id)
            .returning(Subscription.channel_id)
        )
        if channel_id is None:
            raise SubscriptionNotFound
        await session.execute(
            update(Channel).where(Channel.id == channel_id).values(last_followed_at=func.now())
        )


async def _save_channel(session: AsyncSession, found: FoundChannel) -> uuid.UUID:
    """The channel's row, created if this is the first time anyone follows it.

    One statement, so that two people adding a new channel at once still make
    one row. A name YouTube has just given replaces the one stored.
    """
    statement = insert(Channel).values(youtube_channel_id=found.youtube_channel_id, name=found.name)
    channel_id: uuid.UUID | None = await session.scalar(
        statement.on_conflict_do_update(
            index_elements=[Channel.youtube_channel_id],
            set_={"name": func.coalesce(statement.excluded.name, Channel.name)},
        ).returning(Channel.id)
    )
    assert channel_id is not None  # an upsert always returns its row
    return channel_id


async def _subscription(
    session: AsyncSession, user_id: uuid.UUID, subscription_id: uuid.UUID
) -> Subscription:
    """The user's subscription, with its first-sync state worked out now.

    `populate_existing`, because `with_expression` does not refill an object
    the session already holds: read again after a change, it would keep the
    first-sync state of the first read.
    """
    subscription = await session.scalar(
        select(Subscription)
        .options(
            joinedload(Subscription.channel),
            with_expression(Subscription.first_sync_failed, _FIRST_SYNC_FAILED),
        )
        .where(Subscription.id == subscription_id, Subscription.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    if subscription is None:
        raise SubscriptionNotFound
    return subscription
