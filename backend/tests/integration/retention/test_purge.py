"""WI-029 C1 to C3, C5, C6: an administrator purges a channel no one follows, and only such a channel (ADR-0019).

The races are real: two sessions on one PostgreSQL, one held at a lock while
the other acts, waiting on PostgreSQL's own lock table rather than on time.
"""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text, update

from nt2w.accounts.administration import NotPermitted
from nt2w.accounts.tables import AuditAction, AuditEvent, User, UserRole
from nt2w.channels import service as channels
from nt2w.channels.links import ChannelPage
from nt2w.channels.tables import Channel, Subscription, SyncRun
from nt2w.channels.youtube import FoundChannel
from nt2w.jobs.tables import JobStage, ProcessingJob
from nt2w.retention import service as retention
from tests.integration.library_support import add_subscription
from tests.integration.retention.support import (
    FOLLOWED_CHANNEL,
    UNFOLLOWED_CHANNEL,
    SeededChannel,
    Sessions,
    add_account,
    add_sync_request,
    add_sync_run,
    count,
    rows_of,
    seed_channel,
    wait_for_lock_waits,
)

SINGAPORE = ZoneInfo("Asia/Singapore")


class NoYouTube:
    """Every link in these tests is a channel ID: YouTube is never asked."""

    async def resolve(self, page: ChannelPage) -> FoundChannel:
        raise AssertionError("YouTube was asked")


async def purge(sessions: Sessions, administrator: User, channel: SeededChannel) -> None:
    async with sessions() as session:
        await retention.purge_channel(session, administrator, channel.id)


async def follow(sessions: Sessions, user: User, youtube_channel_id: str) -> Subscription:
    async with sessions() as session:
        return await channels.follow_channel(
            session,
            NoYouTube(),
            user.id,
            youtube_channel_id,
            SINGAPORE,
            channel_limit=10,
            follows_per_hour=10,
        )


def nothing_left(rows: dict[str, int]) -> bool:
    return all(count == 0 for count in rows.values())


# C1: a channel someone follows, even paused, is never purged


@pytest.mark.parametrize("enabled", [True, False], ids=["followed", "paused"])
async def test_c1_a_followed_or_paused_channel_is_refused_and_keeps_everything(
    sessions: Sessions, enabled: bool
) -> None:
    administrator = await add_account(sessions, "admin", UserRole.ADMIN)
    user = await add_account(sessions, "user")
    channel = await seed_channel(sessions, FOLLOWED_CHANNEL, user.id)
    async with sessions.begin() as session:
        subscription_id = await add_subscription(session, user.id, channel.id)
        await session.execute(
            update(Subscription).where(Subscription.id == subscription_id).values(enabled=enabled)
        )
    before = await rows_of(sessions, channel)

    with pytest.raises(retention.ChannelFollowed):
        await purge(sessions, administrator, channel)

    assert await rows_of(sessions, channel) == before
    assert await count(sessions, "SELECT count(*) FROM audit_events") == 0


# C2: a follow at the moment of a purge


async def test_c2_a_follow_that_commits_first_makes_the_waiting_purge_refuse(
    sessions: Sessions,
) -> None:
    administrator = await add_account(sessions, "admin", UserRole.ADMIN)
    user = await add_account(sessions, "user")
    channel = await seed_channel(sessions, UNFOLLOWED_CHANNEL, user.id)
    before = await rows_of(sessions, channel)

    async with sessions() as blocker, blocker.begin():
        # The follow has upserted the channel's row, and so locked it, when it
        # writes its sync request: hold it there.
        await blocker.execute(text("LOCK TABLE sync_requests IN ACCESS EXCLUSIVE MODE"))
        following = asyncio.create_task(follow(sessions, user, UNFOLLOWED_CHANNEL))
        await wait_for_lock_waits(sessions, 1)
        purging = asyncio.create_task(purge(sessions, administrator, channel))
        await wait_for_lock_waits(sessions, 2)
    subscription = await following

    with pytest.raises(retention.ChannelFollowed):
        await purging
    assert subscription.channel_id == channel.id
    with_the_first_sync = before | {"sync_history": before["sync_history"] + 1}
    assert await rows_of(sessions, channel) == with_the_first_sync


async def test_c2_a_follow_waiting_on_a_purge_makes_a_new_channel_with_its_own_first_sync(
    sessions: Sessions,
) -> None:
    administrator = await add_account(sessions, "admin", UserRole.ADMIN)
    user = await add_account(sessions, "user")
    channel = await seed_channel(sessions, UNFOLLOWED_CHANNEL, user.id)

    async with sessions() as blocker, blocker.begin():
        # The purge has locked the channel when it deletes the transcripts: hold it there.
        await blocker.execute(text("LOCK TABLE transcript_segments IN ACCESS EXCLUSIVE MODE"))
        purging = asyncio.create_task(purge(sessions, administrator, channel))
        await wait_for_lock_waits(sessions, 1)
        following = asyncio.create_task(follow(sessions, user, UNFOLLOWED_CHANNEL))
        await wait_for_lock_waits(sessions, 2)
    await purging
    subscription = await following

    assert nothing_left(await rows_of(sessions, channel))
    assert subscription.channel_id != channel.id
    async with sessions() as session:
        new_channel = await session.get_one(Channel, subscription.channel_id)
        first_sync_jobs = await session.scalar(
            select(ProcessingJob.stage)
            .join(SyncRun, SyncRun.job_id == ProcessingJob.id)
            .where(SyncRun.subscription_id == subscription.id)
        )
    assert new_channel.youtube_channel_id == UNFOLLOWED_CHANNEL
    assert first_sync_jobs == JobStage.DISCOVERY


# C3: only an active administrator


async def test_c3_a_regular_user_is_refused_and_nothing_is_deleted(sessions: Sessions) -> None:
    user = await add_account(sessions, "user")
    channel = await seed_channel(sessions, UNFOLLOWED_CHANNEL, user.id)
    before = await rows_of(sessions, channel)

    with pytest.raises(NotPermitted):
        await purge(sessions, user, channel)
    with pytest.raises(NotPermitted):
        async with sessions() as session:
            await retention.list_unreferenced_channels(session, user)

    assert await rows_of(sessions, channel) == before


async def test_c3_an_administrator_demoted_before_the_purge_is_refused(
    sessions: Sessions,
) -> None:
    administrator = await add_account(sessions, "admin", UserRole.ADMIN)
    channel = await seed_channel(sessions, UNFOLLOWED_CHANNEL, administrator.id)
    before = await rows_of(sessions, channel)
    async with sessions.begin() as session:
        await session.execute(
            update(User).where(User.id == administrator.id).values(role=UserRole.USER)
        )

    # `administrator` still says admin: it was read before the change, as a
    # request's user is read when the request starts.
    with pytest.raises(NotPermitted):
        await purge(sessions, administrator, channel)

    assert await rows_of(sessions, channel) == before


# C5: everything that hangs off the channel goes, nothing else does


async def test_c5_a_purge_deletes_the_channel_with_everything_that_hangs_off_it_and_nothing_else(
    sessions: Sessions,
) -> None:
    administrator = await add_account(sessions, "admin", UserRole.ADMIN)
    user = await add_account(sessions, "user")
    purged = await seed_channel(sessions, UNFOLLOWED_CHANNEL, user.id)
    kept = await seed_channel(sessions, FOLLOWED_CHANNEL, user.id)
    async with sessions.begin() as session:
        await add_subscription(session, user.id, kept.id)
        # A check of all the user's channels: one run on each.
        both = await add_sync_request(session, user.id)
        await add_sync_run(session, both, user.id, purged.id)
        await add_sync_run(session, both, user.id, kept.id)
    purged_jobs_with_the_shared_request = SeededChannel(
        purged.id,
        purged.youtube_channel_id,
        purged.video_ids,
        purged.job_ids + await _job_ids_of_runs(sessions, both, purged),
        purged.request_id,
    )
    purged_rows = await rows_of(sessions, purged_jobs_with_the_shared_request)
    kept_rows = await rows_of(sessions, kept)
    destinations = await count(sessions, "SELECT count(*) FROM notification_destinations")
    assert all(rows > 0 for rows in purged_rows.values()), purged_rows

    await purge(sessions, administrator, purged)

    assert nothing_left(await rows_of(sessions, purged_jobs_with_the_shared_request))
    assert await rows_of(sessions, kept) == kept_rows
    assert await count(sessions, "SELECT count(*) FROM notification_destinations") == destinations
    requests = "SELECT count(*) FROM sync_requests WHERE id = :id"
    assert await count(sessions, requests, id=purged.request_id) == 0  # left without runs
    assert await count(sessions, requests, id=kept.request_id) == 1
    assert await count(sessions, requests, id=both) == 1  # its run on the kept channel stays
    async with sessions() as session:
        [event] = await session.scalars(select(AuditEvent))
    assert event.actor_user_id == administrator.id
    assert event.action == AuditAction.CHANNEL_PURGED
    assert event.target_id == purged.id
    assert event.details == {
        "youtube_channel_id": UNFOLLOWED_CHANNEL,
        "name": f"Channel {UNFOLLOWED_CHANNEL[2:8]}",
        "videos": "2",
    }


async def _job_ids_of_runs(
    sessions: Sessions, request_id: uuid.UUID, channel: SeededChannel
) -> list[uuid.UUID]:
    async with sessions() as session:
        return list(
            await session.scalars(
                select(SyncRun.job_id).where(
                    SyncRun.request_id == request_id, SyncRun.channel_id == channel.id
                )
            )
        )


# C6: the list


async def test_c6_only_channels_with_no_subscription_rows_are_listed_longest_unfollowed_first(
    sessions: Sessions,
) -> None:
    administrator = await add_account(sessions, "admin", UserRole.ADMIN)
    user = await add_account(sessions, "user")
    followed = await seed_channel(sessions, FOLLOWED_CHANNEL, user.id)
    paused = await seed_channel(sessions, "UCpausedchannel000000000", user.id)
    left_long_ago = await seed_channel(sessions, UNFOLLOWED_CHANNEL, user.id)
    left_lately = await seed_channel(sessions, "UClatelyleftchannel00000", user.id)
    now = datetime.now(UTC)
    async with sessions.begin() as session:
        await add_subscription(session, user.id, followed.id)
        paused_subscription = await add_subscription(session, user.id, paused.id)
        await session.execute(
            update(Subscription).where(Subscription.id == paused_subscription).values(enabled=False)
        )
        for channel, left in ((left_long_ago, now - timedelta(days=90)), (left_lately, now)):
            await session.execute(
                update(Channel).where(Channel.id == channel.id).values(last_followed_at=left)
            )

    async with sessions() as session:
        listed = await retention.list_unreferenced_channels(session, administrator)

    assert [channel.id for channel in listed] == [left_long_ago.id, left_lately.id]
    assert listed[0].youtube_channel_id == UNFOLLOWED_CHANNEL
    assert listed[0].name == f"Channel {UNFOLLOWED_CHANNEL[2:8]}"
    assert listed[0].video_count == 2
    assert listed[0].last_followed_at == now - timedelta(days=90)


async def test_c6_a_channel_that_does_not_exist_is_not_found(sessions: Sessions) -> None:
    administrator = await add_account(sessions, "admin", UserRole.ADMIN)
    user = await add_account(sessions, "user")
    channel = await seed_channel(sessions, UNFOLLOWED_CHANNEL, user.id)
    await purge(sessions, administrator, channel)

    with pytest.raises(retention.ChannelNotFound):
        await purge(sessions, administrator, channel)
    assert await count(sessions, "SELECT count(*) FROM audit_events") == 1
