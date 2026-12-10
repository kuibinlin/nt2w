"""WI-029 C3, C5, C6 through the API: `/admin/unreferenced-channels`, for administrators only.

The refusals (C3) were written before the routes.
"""

from http import HTTPStatus

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from nt2w.accounts.tables import User, UserRole
from tests.integration.conftest import SignedInUser, TwoUsers
from tests.integration.library_support import add_subscription
from tests.integration.retention.support import (
    FOLLOWED_CHANNEL,
    UNFOLLOWED_CHANNEL,
    SeededChannel,
    Sessions,
    rows_of,
    seed_channel,
)

LIST = "/admin/unreferenced-channels"


async def make_administrator(sessions: Sessions, user: SignedInUser) -> SignedInUser:
    async with sessions.begin() as session:
        await session.execute(update(User).where(User.id == user.id).values(role=UserRole.ADMIN))
    return user


async def seeded(sessions: Sessions, two_users: TwoUsers) -> tuple[SeededChannel, SeededChannel]:
    """A channel no one follows, and one the second user follows."""
    unfollowed = await seed_channel(sessions, UNFOLLOWED_CHANNEL, two_users.second.id)
    followed = await seed_channel(sessions, FOLLOWED_CHANNEL, two_users.second.id)
    async with sessions.begin() as session:
        await add_subscription(session, two_users.second.id, followed.id)
    return unfollowed, followed


# C3: only an administrator


async def test_c3_a_regular_user_may_neither_list_nor_purge(
    sessions: Sessions, two_users: TwoUsers
) -> None:
    unfollowed, _ = await seeded(sessions, two_users)
    before = await rows_of(sessions, unfollowed)
    user = two_users.first

    for response in (user.get(LIST), user.delete(f"{LIST}/{unfollowed.id}")):
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.json()["code"] == "not_permitted"
    assert await rows_of(sessions, unfollowed) == before


async def test_c3_nobody_signed_in_is_asked_to_sign_in(
    sessions: Sessions, two_users: TwoUsers, api_client: TestClient
) -> None:
    unfollowed, _ = await seeded(sessions, two_users)
    before = await rows_of(sessions, unfollowed)

    for response in (api_client.get(LIST), api_client.delete(f"{LIST}/{unfollowed.id}")):
        assert response.status_code == HTTPStatus.UNAUTHORIZED
    assert await rows_of(sessions, unfollowed) == before


async def test_c3_a_purge_sent_from_another_site_is_refused(
    sessions: Sessions, two_users: TwoUsers
) -> None:
    unfollowed, _ = await seeded(sessions, two_users)
    before = await rows_of(sessions, unfollowed)
    administrator = await make_administrator(sessions, two_users.first)

    response = administrator.delete(
        f"{LIST}/{unfollowed.id}", headers={"sec-fetch-site": "cross-site"}
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert response.json()["code"] == "cross_site_request"
    assert await rows_of(sessions, unfollowed) == before


# C5, C6: the list and the purge


async def test_c6_an_administrator_lists_only_the_channels_no_one_follows(
    sessions: Sessions, two_users: TwoUsers
) -> None:
    unfollowed, _ = await seeded(sessions, two_users)
    administrator = await make_administrator(sessions, two_users.first)

    response = administrator.get(LIST)

    assert response.status_code == HTTPStatus.OK
    assert response.json() == {
        "channels": [
            {
                "id": str(unfollowed.id),
                "youtube_channel_id": UNFOLLOWED_CHANNEL,
                "youtube_url": f"https://www.youtube.com/channel/{UNFOLLOWED_CHANNEL}",
                "name": f"Channel {UNFOLLOWED_CHANNEL[2:8]}",
                "video_count": 2,
                "last_followed_at": None,
            }
        ]
    }


async def test_c5_an_administrator_purges_a_channel_no_one_follows_once(
    sessions: Sessions, two_users: TwoUsers
) -> None:
    unfollowed, followed = await seeded(sessions, two_users)
    kept_rows = await rows_of(sessions, followed)
    administrator = await make_administrator(sessions, two_users.first)

    purged = administrator.delete(f"{LIST}/{unfollowed.id}")
    again = administrator.delete(f"{LIST}/{unfollowed.id}")

    assert purged.status_code == HTTPStatus.NO_CONTENT
    assert all(rows == 0 for rows in (await rows_of(sessions, unfollowed)).values())
    assert await rows_of(sessions, followed) == kept_rows
    assert again.status_code == HTTPStatus.NOT_FOUND
    assert administrator.get(LIST).json() == {"channels": []}


async def test_c1_purging_a_followed_channel_answers_conflict_and_keeps_it(
    sessions: Sessions, two_users: TwoUsers
) -> None:
    _, followed = await seeded(sessions, two_users)
    before = await rows_of(sessions, followed)
    administrator = await make_administrator(sessions, two_users.first)

    response = administrator.delete(f"{LIST}/{followed.id}")

    assert response.status_code == HTTPStatus.CONFLICT
    assert response.json()["code"] == "channel_followed"
    assert await rows_of(sessions, followed) == before


@pytest.mark.parametrize("channel_id", ["not-a-uuid", "00000000-0000-4000-8000-000000000000"])
async def test_c6_a_malformed_or_unknown_channel_is_not_found(
    sessions: Sessions, two_users: TwoUsers, channel_id: str
) -> None:
    administrator = await make_administrator(sessions, two_users.first)

    response = administrator.delete(f"{LIST}/{channel_id}")

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert response.json()["code"] == "not_found"
