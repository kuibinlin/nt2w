"""WI-019 AC-04, C5 to C9: checks asked for by hand, their limits, their progress, and keeping them each user's own.

The cross-user, duplicate and refusal tests were written before the routes.
Every test drives the real API against a migrated PostgreSQL database; the
discovery jobs' work runs directly, with fake sources at YouTube's edge.
"""

import asyncio
import uuid
from datetime import date, datetime, timedelta
from functools import partial
from http import HTTPStatus
from typing import Any
from zoneinfo import ZoneInfo

import httpx2
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from n2watch.channels.sync_job import run_sync
from n2watch.channels.tables import Subscription, SyncRequest, SyncRun, SyncTrigger
from n2watch.core.settings import JobSettings, Settings
from n2watch.discovery.sources import UploadList
from n2watch.jobs.tables import JobStage, JobStatus, ProcessingJob
from n2watch.jobs.worker import run_job
from n2watch.scheduling import manual
from n2watch.videos.tables import Video
from tests.integration.conftest import SignedInUser, TwoUsers
from tests.integration.scheduling.support import FakeSource, Sessions, database_now, load, upload

SINGAPORE = ZoneInfo("Asia/Singapore")
CHANNEL_ID = "UCabcdefghijklmnopqrstuv"
OTHER_CHANNEL_ID = "UC0123456789_-ABCDEFGHIJ"


def followed(user: SignedInUser, channel_id: str = CHANNEL_ID) -> str:
    response = user.post("/subscriptions", json={"channel": channel_id})
    assert response.status_code == HTTPStatus.CREATED, response.text
    subscription_id: str = response.json()["id"]
    return subscription_id


def ask(
    user: SignedInUser, first: date, last: date | None = None, subscription_id: str | None = None
) -> httpx2.Response:
    body: dict[str, Any] = {"from_date": first.isoformat(), "to_date": (last or first).isoformat()}
    if subscription_id is not None:
        body["subscription_id"] = subscription_id
    return user.post("/sync-requests", json=body)


def accepted(response: httpx2.Response) -> dict[str, Any]:
    assert response.status_code == HTTPStatus.ACCEPTED, response.text
    body: dict[str, Any] = response.json()
    return body


def without_request_id(response: httpx2.Response) -> dict[str, object]:
    body: dict[str, object] = response.json()
    body.pop("request_id")
    return body


async def local_today(sessions: Sessions) -> date:
    return (await database_now(sessions)).astimezone(SINGAPORE).date()


async def manual_requests(sessions: Sessions) -> list[SyncRequest]:
    async with sessions() as session:
        return list(
            await session.scalars(
                select(SyncRequest).where(SyncRequest.trigger_type == SyncTrigger.MANUAL)
            )
        )


async def runs_of_request(sessions: Sessions, request_id: str) -> list[SyncRun]:
    async with sessions() as session:
        return list(
            await session.scalars(
                select(SyncRun).where(SyncRun.request_id == uuid.UUID(request_id))
            )
        )


# C8: wrong user, signed out, another site.


async def test_c8_another_users_request_answers_like_a_missing_one(
    two_users: TwoUsers, sessions: Sessions
) -> None:
    first, second = two_users
    followed(first)
    request = accepted(ask(first, await local_today(sessions)))

    someone_elses = second.get(f"/sync-requests/{request['id']}")
    missing = second.get(f"/sync-requests/{uuid.uuid4()}")
    malformed = second.get("/sync-requests/not-an-id")

    assert someone_elses.status_code == missing.status_code == HTTPStatus.NOT_FOUND
    assert without_request_id(someone_elses) == without_request_id(missing)
    assert without_request_id(malformed) == without_request_id(missing)
    assert first.get(f"/sync-requests/{request['id']}").status_code == HTTPStatus.OK


async def test_c8_lists_hold_only_the_users_own_requests(
    two_users: TwoUsers, sessions: Sessions
) -> None:
    first, second = two_users
    followed(first)
    followed(second)  # the same channel: shared, but each request is its owner's
    mine = accepted(ask(first, await local_today(sessions)))

    listed = [item["id"] for item in second.get("/sync-requests").json()["items"]]

    assert mine["id"] not in listed
    assert len(listed) == 1  # the second user's own first sync, and nothing else
    assert [item["id"] for item in first.get("/sync-requests").json()["items"]][0] == mine["id"]


async def test_c8_naming_another_users_subscription_answers_like_a_missing_one_and_starts_nothing(
    two_users: TwoUsers, sessions: Sessions
) -> None:
    first, second = two_users
    firsts_subscription = followed(first)
    followed(second, OTHER_CHANNEL_ID)
    today = await local_today(sessions)

    someone_elses = ask(second, today, subscription_id=firsts_subscription)
    missing = ask(second, today, subscription_id=str(uuid.uuid4()))

    assert someone_elses.status_code == missing.status_code == HTTPStatus.NOT_FOUND
    assert without_request_id(someone_elses) == without_request_id(missing)
    assert await manual_requests(sessions) == []


def test_c8_every_route_needs_a_signed_in_user(api_client: TestClient) -> None:
    for method, path, body in (
        ("GET", "/sync-requests", None),
        ("GET", f"/sync-requests/{uuid.uuid4()}", None),
        ("POST", "/sync-requests", {"from_date": "2026-12-05", "to_date": "2026-12-05"}),
        ("GET", "/schedule", None),
        ("PUT", "/schedule", {"check_times": ["08:00"], "enabled": True}),
    ):
        response = api_client.request(method, path, json=body)
        assert response.status_code == HTTPStatus.UNAUTHORIZED, (method, path)


async def test_c8_a_request_sent_from_another_site_is_refused_and_starts_nothing(
    two_users: TwoUsers, sessions: Sessions
) -> None:
    followed(two_users.first)
    body = {"from_date": (await local_today(sessions)).isoformat()}
    body["to_date"] = body["from_date"]

    response = two_users.first.post(
        "/sync-requests", json=body, headers={"sec-fetch-site": "cross-site"}
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert await manual_requests(sessions) == []
    changed = two_users.first.request(
        "PUT",
        "/schedule",
        json={"check_times": ["03:00"], "enabled": True},
        headers={"sec-fetch-site": "cross-site"},
    )
    assert changed.status_code == HTTPStatus.FORBIDDEN
    assert two_users.first.get("/schedule").json()["is_default"] is True


# C6: windows and refusals.


async def test_ac04_a_past_date_becomes_its_local_day_and_returns_at_once(
    two_users: TwoUsers, sessions: Sessions
) -> None:
    subscription_id = followed(two_users.first)
    past = await local_today(sessions) - timedelta(days=10)

    request = accepted(ask(two_users.first, past, subscription_id=subscription_id))

    assert (request["trigger"], request["status"], request["already_requested"]) == (
        "manual",
        "pending",
        False,
    )
    assert (request["from_date"], request["to_date"]) == (past.isoformat(), past.isoformat())
    [run] = request["runs"]
    assert run["channel"]["youtube_channel_id"] == CHANNEL_ID
    assert datetime.fromisoformat(run["window_start"]) == datetime.combine(
        past, datetime.min.time(), SINGAPORE
    )
    assert datetime.fromisoformat(run["window_end"]) == datetime.combine(
        past + timedelta(days=1), datetime.min.time(), SINGAPORE
    )


async def test_wi019_c6_a_range_ending_today_ends_at_the_request_and_covers_every_enabled_channel(
    two_users: TwoUsers, sessions: Sessions
) -> None:
    first = two_users.first
    followed(first)
    paused = followed(first, OTHER_CHANNEL_ID)
    first.patch(f"/subscriptions/{paused}", json={"enabled": False})
    today = await local_today(sessions)

    request = accepted(ask(first, today - timedelta(days=2), today))

    [run] = request["runs"]
    assert run["channel"]["youtube_channel_id"] == CHANNEL_ID
    assert run["window_end"] == request["created_at"]


async def test_wi019_c6_dates_that_cannot_be_checked_are_refused_with_a_reason_and_start_nothing(
    two_users: TwoUsers, sessions: Sessions, api_settings: Settings
) -> None:
    first = two_users.first
    followed(first)
    today = await local_today(sessions)
    too_long_ago = today - timedelta(days=api_settings.sync_max_days)

    for first_date, last_date, field in (
        (today, today + timedelta(days=1), "body.to_date"),
        (today + timedelta(days=1), today + timedelta(days=1), "body.to_date"),
        (today, today - timedelta(days=1), "body.to_date"),
        (too_long_ago, today, "body.from_date"),
        (date(1, 1, 1), date(1, 1, 1), "body.from_date"),
        (date(2004, 12, 31), date(2005, 1, 1), "body.from_date"),
    ):
        response = ask(first, first_date, last_date)
        assert response.status_code == HTTPStatus.UNPROCESSABLE_CONTENT, (first_date, last_date)
        assert [error["field"] for error in response.json()["errors"]] == [field]
    assert await manual_requests(sessions) == []
    # The longest range allowed is accepted.
    accepted(ask(first, too_long_ago + timedelta(days=1), today))


async def test_wi019_c6_a_paused_channel_or_no_channel_at_all_is_refused(
    two_users: TwoUsers, sessions: Sessions
) -> None:
    first, second = two_users
    subscription_id = followed(first)
    first.patch(f"/subscriptions/{subscription_id}", json={"enabled": False})
    today = await local_today(sessions)

    paused = ask(first, today, subscription_id=subscription_id)
    all_paused = ask(first, today)
    following_nothing = ask(second, today)

    assert (paused.status_code, paused.json()["code"]) == (
        HTTPStatus.CONFLICT,
        "subscription_paused",
    )
    for response in (all_paused, following_nothing):
        assert (response.status_code, response.json()["code"]) == (
            HTTPStatus.CONFLICT,
            "no_channels_to_check",
        )
    assert await manual_requests(sessions) == []


# C7: duplicates and the hourly limit.


async def test_wi019_c7_asking_again_while_the_first_is_unfinished_returns_the_first(
    two_users: TwoUsers, sessions: Sessions
) -> None:
    first = two_users.first
    subscription_id = followed(first)
    followed(first, OTHER_CHANNEL_ID)
    yesterday = await local_today(sessions) - timedelta(days=1)
    original = accepted(ask(first, yesterday))

    again = accepted(ask(first, yesterday))
    other_scope = accepted(ask(first, yesterday, subscription_id=subscription_id))

    assert (again["id"], again["already_requested"]) == (original["id"], True)
    assert other_scope["id"] != original["id"]  # one channel of two is not "all of them"
    assert len(await manual_requests(sessions)) == 2


async def test_wi019_c7_a_request_is_the_same_only_for_the_same_channels_as_they_are_now(
    two_users: TwoUsers, sessions: Sessions
) -> None:
    first = two_users.first
    removed = followed(first)
    yesterday = await local_today(sessions) - timedelta(days=1)
    one_channel = accepted(ask(first, yesterday, subscription_id=removed))
    assert first.delete(f"/subscriptions/{removed}").status_code == HTTPStatus.NO_CONTENT
    followed(first, OTHER_CHANNEL_ID)

    all_channels = accepted(ask(first, yesterday))

    # The removed channel's request no longer names it; it is not "all channels".
    assert all_channels["id"] != one_channel["id"]
    assert [run["channel"]["youtube_channel_id"] for run in all_channels["runs"]] == [
        OTHER_CHANNEL_ID
    ]


async def test_wi019_c7_two_identical_requests_at_once_make_one(
    two_users: TwoUsers, sessions: Sessions, api_settings: Settings
) -> None:
    first = two_users.first
    followed(first)
    yesterday = await local_today(sessions) - timedelta(days=1)

    async def request_once() -> tuple[uuid.UUID, bool]:
        async with sessions() as session:
            return await manual.request_manual_sync(
                session,
                api_settings,
                first.id,
                api_settings.default_timezone,
                yesterday,
                yesterday,
                None,
            )

    outcomes = await asyncio.gather(request_once(), request_once())

    assert outcomes[0][0] == outcomes[1][0]
    assert sorted(is_new for _, is_new in outcomes) == [False, True]
    assert len(await manual_requests(sessions)) == 1


async def test_wi019_c7_a_request_after_the_hourly_limit_is_refused_with_retry_after(
    two_users: TwoUsers, sessions: Sessions, api_settings: Settings
) -> None:
    first = two_users.first
    followed(first)
    today = await local_today(sessions)
    for days_back in range(api_settings.manual_syncs_per_hour):
        accepted(ask(first, today - timedelta(days=days_back)))

    refused = ask(first, today - timedelta(days=20))

    assert refused.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert refused.json()["code"] == "too_many_syncs"
    assert 3500 < int(refused.headers["retry-after"]) <= 3601
    assert len(await manual_requests(sessions)) == api_settings.manual_syncs_per_hour
    # The other user's limit is their own.
    followed(two_users.second)
    accepted(ask(two_users.second, today))


# AC-04 and C5: what a manual run discovers and marks.


class ShortFeed:
    """The RSS feed: only its few newest uploads, so it does not reach back to an old date."""

    def __init__(self) -> None:
        self.asked = 0

    async def uploads_since(self, youtube_channel_id: str, since: datetime) -> UploadList:
        self.asked += 1
        return UploadList([], complete=False)


async def test_ac04_a_manual_sync_of_a_past_date_finds_only_that_dates_uploads_beyond_the_feed(
    two_users: TwoUsers, sessions: Sessions, job_settings: JobSettings
) -> None:
    first = two_users.first
    subscription_id = followed(first)
    past = await local_today(sessions) - timedelta(days=10)
    request = accepted(ask(first, past, subscription_id=subscription_id))
    [run] = await runs_of_request(sessions, request["id"])
    local_noon = datetime.combine(past, datetime.min.time(), SINGAPORE) + timedelta(hours=12)
    history = FakeSource(
        [
            upload("onthatdate1", local_noon),
            upload("daybefore01", local_noon - timedelta(days=1)),
            upload("dayafter001", local_noon + timedelta(days=1)),
        ]
    )
    feed = ShortFeed()
    watermark_before = (
        await load(sessions, Subscription, uuid.UUID(subscription_id))
    ).last_successful_discovery_at

    await run_job(
        sessions,
        job_settings,
        run.job_id,
        partial(run_sync, sessions, job_settings, [feed, history]),
    )

    assert (feed.asked, len(history.asked)) == (1, 1)  # not limited to the feed's history
    async with sessions() as session:
        saved = set(await session.scalars(select(Video.youtube_video_id)))
    assert saved == {"onthatdate1"}
    finished = first.get(f"/sync-requests/{request['id']}").json()
    assert finished["status"] == "succeeded"
    assert finished["runs"][0]["discovered_count"] == 1
    # C5: a manual run marks neither the watermark nor the first sync.
    subscription = await load(sessions, Subscription, uuid.UUID(subscription_id))
    assert subscription.last_successful_discovery_at == watermark_before
    assert subscription.initial_sync_completed_at is None


# C9: progress.


async def test_wi019_c9_a_request_is_pending_then_running_and_a_run_whose_job_failed_shows_failed(
    two_users: TwoUsers, sessions: Sessions
) -> None:
    first = two_users.first
    followed(first)
    followed(first, OTHER_CHANNEL_ID)
    request = accepted(ask(first, await local_today(sessions) - timedelta(days=1)))
    one, other = await runs_of_request(sessions, request["id"])

    def status() -> str:
        answer: str = first.get(f"/sync-requests/{request['id']}").json()["status"]
        return answer

    assert status() == "pending"
    await set_job_status(sessions, one.job_id, JobStatus.RUNNING)
    assert status() == "running"
    # The worker was killed on the last attempt: the job failed, the run is still marked pending.
    await set_job_status(sessions, one.job_id, JobStatus.FAILED)
    assert status() == "running"  # the other channel is still waiting
    await set_job_status(sessions, other.job_id, JobStatus.FAILED)
    async with sessions.begin() as session:
        await session.execute(
            update(SyncRun)
            .where(SyncRun.id == other.id)
            .values(last_error="yt-dlp: ERROR at /internal/path")
        )
    answer = first.get(f"/sync-requests/{request['id']}")
    finished = answer.json()
    assert finished["status"] == "failed"
    assert {run["status"] for run in finished["runs"]} == {"failed"}
    assert "/internal/path" not in answer.text  # the error's detail is for the logs only


async def set_job_status(sessions: Sessions, job_id: uuid.UUID, status: JobStatus) -> None:
    async with sessions.begin() as session:
        await session.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id)
            .values(status=status, finished_at=func.now() if status == JobStatus.FAILED else None)
        )


async def test_wi019_c9_the_list_reads_newest_first_in_pages(
    two_users: TwoUsers, sessions: Sessions
) -> None:
    first = two_users.first
    followed(first)  # its first sync is the oldest request
    today = await local_today(sessions)
    asked = [
        accepted(ask(first, today - timedelta(days=days_back)))["id"] for days_back in (3, 2, 1)
    ]

    first_page = first.get("/sync-requests", params={"limit": 2}).json()
    second_page = first.get(
        "/sync-requests", params={"limit": 2, "cursor": first_page["next_cursor"]}
    ).json()

    listed = [item["id"] for item in first_page["items"] + second_page["items"]]
    assert listed[:3] == list(reversed(asked))
    assert second_page["items"][-1]["trigger"] == "initial"
    assert second_page["next_cursor"] is None
    assert first.get("/sync-requests", params={"cursor": "tampered"}).status_code == 400


async def test_wi019_c9_discovery_jobs_of_manual_requests_are_their_own(
    two_users: TwoUsers, sessions: Sessions
) -> None:
    first = two_users.first
    followed(first)
    followed(first, OTHER_CHANNEL_ID)
    request = accepted(ask(first, await local_today(sessions)))

    runs = await runs_of_request(sessions, request["id"])

    assert len({run.job_id for run in runs}) == 2
    async with sessions() as session:
        stages = set(
            await session.scalars(
                select(ProcessingJob.stage).where(
                    ProcessingJob.id.in_([run.job_id for run in runs])
                )
            )
        )
    assert stages == {JobStage.DISCOVERY}
