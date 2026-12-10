"""WI-029 C7: one user follows at most `NT2W_CHANNELS_PER_USER` channels (ADR-0020).

Tested through the API with a quota of two; the race for the last place is
tested through the service, with two sessions at once.
"""

import asyncio
from collections.abc import Iterator
from http import HTTPStatus
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from nt2w.channels import service
from nt2w.core.database import create_database_engine
from nt2w.core.settings import Settings
from nt2w.main import create_app
from tests.integration.accounts_support import run_sql
from tests.integration.conftest import FakeChannelResolver, SignedInUser, TwoUsers
from tests.integration.retention.support import wait_for_lock_waits

QUOTA = 2
FIRST, SECOND, THIRD = (f"UC{number:022d}" for number in (1, 2, 3))


@pytest.fixture
def quota_users(
    api_settings: Settings, two_users: TwoUsers, channel_resolver: FakeChannelResolver
) -> Iterator[TwoUsers]:
    """The two users, on an API that lets each follow two channels."""
    settings = api_settings.model_copy(update={"channels_per_user": QUOTA})
    with TestClient(create_app(settings, channel_resolver=channel_resolver)) as client:
        yield TwoUsers(
            *(
                SignedInUser(user.id, user.username, user.session_token, client)
                for user in two_users
            )
        )


def follow(user: SignedInUser, channel: str) -> int:
    return user.post("/subscriptions", json={"channel": channel}).status_code


def test_c7_one_channel_past_the_quota_is_refused_and_nothing_is_written(
    quota_users: TwoUsers, api_settings: Settings
) -> None:
    first = quota_users.first
    assert [follow(first, FIRST), follow(first, SECOND)] == [HTTPStatus.CREATED] * 2

    response = first.post("/subscriptions", json={"channel": THIRD})

    assert response.status_code == HTTPStatus.CONFLICT
    assert response.json()["code"] == "channel_limit_reached"
    assert "2 channels" in response.json()["detail"]
    assert (
        run_sql(api_settings, f"SELECT 1 FROM channels WHERE youtube_channel_id = '{THIRD}'") == []
    )
    assert run_sql(api_settings, "SELECT count(*) FROM processing_jobs") == [(2,)]


def test_c7_a_channel_already_followed_is_answered_as_such_at_the_quota(
    quota_users: TwoUsers,
) -> None:
    first = quota_users.first
    follow(first, FIRST)
    follow(first, SECOND)

    response = first.post("/subscriptions", json={"channel": FIRST})

    assert response.json()["code"] == "already_subscribed"


def test_c7_removing_a_channel_frees_a_place_and_another_user_has_places_of_their_own(
    quota_users: TwoUsers,
) -> None:
    first, second = quota_users
    follow(first, FIRST)
    follow(first, SECOND)

    assert [follow(second, FIRST), follow(second, THIRD)] == [HTTPStatus.CREATED] * 2
    [subscription, *_] = first.get("/subscriptions").json()["items"]
    first.delete(f"/subscriptions/{subscription['id']}")
    assert follow(first, THIRD) == HTTPStatus.CREATED


def test_c7_two_follows_at_once_for_the_last_place_make_one(
    two_users: TwoUsers, api_settings: Settings, channel_resolver: FakeChannelResolver
) -> None:
    timezone = ZoneInfo("Asia/Singapore")

    async def follow_two_at_once() -> list[object]:
        engine = create_database_engine(api_settings)
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        async def follow_one(channel: str) -> object:
            async with sessions() as session:
                return await service.follow_channel(
                    session,
                    channel_resolver,
                    two_users.first.id,
                    channel,
                    timezone,
                    channel_limit=1,
                    follows_per_hour=10,
                )

        try:
            async with sessions() as blocker, blocker.begin():
                # The first follow has counted its place and stops at its first
                # sync's outbox event, uncommitted, while the second one starts.
                await blocker.execute(text("LOCK TABLE outbox_events IN ACCESS EXCLUSIVE MODE"))
                first = asyncio.create_task(follow_one(FIRST))
                await wait_for_lock_waits(sessions, 1)
                second = asyncio.create_task(follow_one(SECOND))
                await wait_for_lock_waits(sessions, 2)
            return list(await asyncio.gather(first, second, return_exceptions=True))
        finally:
            await engine.dispose()

    outcomes = asyncio.run(follow_two_at_once())

    refused = [outcome for outcome in outcomes if isinstance(outcome, service.ChannelLimitReached)]
    assert len(refused) == 1, outcomes
    assert run_sql(api_settings, "SELECT count(*) FROM subscriptions") == [(1,)]
