"""WI-039: a failed first sync says so, and the person can start it again (UX-098, FR-04).

A first sync has failed when the subscription is on, its first sync has not
finished, and the job of its latest first sync failed. Only then does
`POST /subscriptions/{id}/first-sync` start a new one; otherwise it changes
nothing. The job's status is set by hand here: the worker is not running.
"""

import uuid
from http import HTTPStatus
from typing import Any

import httpx2

from nt2w.core.settings import Settings
from tests.integration.accounts_support import run_sql
from tests.integration.conftest import SignedInUser, TwoUsers

CHANNEL_ID = "UCabcdefghijklmnopqrstuv"


def follow(user: SignedInUser) -> dict[str, Any]:
    response = user.post("/subscriptions", json={"channel": CHANNEL_ID})
    assert response.status_code == HTTPStatus.CREATED, response.text
    subscription: dict[str, Any] = response.json()
    return subscription


def listed(user: SignedInUser) -> dict[str, Any]:
    [subscription] = user.get("/subscriptions").json()["items"]
    assert isinstance(subscription, dict)
    return subscription


def set_jobs(settings: Settings, status: str) -> None:
    run_sql(settings, f"UPDATE processing_jobs SET status = '{status}'")


def first_syncs_started(settings: Settings) -> list[tuple[object, ...]]:
    """How many first-sync requests, runs and discovery jobs there are."""
    return run_sql(
        settings,
        "SELECT (SELECT count(*) FROM sync_requests WHERE trigger_type = 'initial'),"
        " (SELECT count(*) FROM sync_history),"
        " (SELECT count(*) FROM processing_jobs WHERE stage = 'discovery')",
    )


def restart(user: SignedInUser, subscription_id: str) -> httpx2.Response:
    return user.post(f"/subscriptions/{subscription_id}/first-sync")


# C1: the list says when a first sync failed, and only then


def test_c1_a_first_sync_whose_job_failed_is_listed_as_failed(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    follow(first)
    set_jobs(api_settings, "failed")

    assert listed(first)["first_sync_failed"] is True


def test_c1_a_first_sync_whose_run_failed_is_failed_even_if_its_job_then_succeeded(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    # A worker stopped after marking the run failed gives its job back; the
    # next attempt finds no run to do and succeeds. The Schedule page shows the
    # run failed, and so does this.
    first = two_users.first
    subscription = follow(first)
    set_jobs(api_settings, "succeeded")
    run_sql(api_settings, "UPDATE sync_history SET status = 'failed', completed_at = now()")

    assert listed(first)["first_sync_failed"] is True
    assert restart(first, subscription["id"]).json()["first_sync_failed"] is False
    assert first_syncs_started(api_settings) == [(2, 2, 2)]


def test_c1_a_run_marked_failed_while_its_job_still_runs_is_not_failed_yet(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    follow(first)
    set_jobs(api_settings, "running")
    run_sql(api_settings, "UPDATE sync_history SET status = 'failed', completed_at = now()")

    assert listed(first)["first_sync_failed"] is False


def test_c1_a_first_sync_waiting_running_or_retrying_is_not_failed(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    assert follow(first)["first_sync_failed"] is False

    for status in ("queued", "running", "retry_wait"):
        set_jobs(api_settings, status)
        assert listed(first)["first_sync_failed"] is False, status


def test_c1_a_finished_first_sync_is_not_failed_even_if_a_later_one_failed(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    follow(first)
    set_jobs(api_settings, "failed")
    run_sql(api_settings, "UPDATE subscriptions SET initial_sync_completed_at = now()")

    assert listed(first)["first_sync_failed"] is False


def test_c1_a_paused_subscription_is_not_listed_as_failed(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    subscription = follow(first)
    set_jobs(api_settings, "failed")

    paused = first.patch(f"/subscriptions/{subscription['id']}", json={"enabled": False})

    assert paused.json()["first_sync_failed"] is False
    assert listed(first)["first_sync_failed"] is False


def test_c1_resuming_answers_with_the_first_sync_it_started(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    subscription = follow(first)
    set_jobs(api_settings, "failed")
    first.patch(f"/subscriptions/{subscription['id']}", json={"enabled": False})

    resumed = first.patch(f"/subscriptions/{subscription['id']}", json={"enabled": True})

    assert resumed.json()["first_sync_failed"] is False
    assert listed(first)["first_sync_failed"] is False


def test_c1_a_failed_check_of_past_dates_is_not_a_failed_first_sync(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    subscription = follow(first)
    asked = first.post(
        "/sync-requests",
        json={
            "from_date": "2025-01-06",
            "to_date": "2025-01-06",
            "subscription_id": subscription["id"],
        },
    )
    assert asked.status_code == HTTPStatus.ACCEPTED, asked.text
    run_sql(
        api_settings,
        "UPDATE processing_jobs SET status = 'failed' WHERE id IN (SELECT r.job_id"
        " FROM sync_history r JOIN sync_requests q ON q.id = r.request_id"
        " WHERE q.trigger_type = 'manual')",
    )

    assert run_sql(api_settings, "SELECT status FROM processing_jobs ORDER BY created_at") == [
        ("queued",),
        ("failed",),
    ]
    assert listed(first)["first_sync_failed"] is False


# C2: trying again starts a new first sync


def test_c2_trying_a_failed_first_sync_again_queues_a_new_one_and_answers_it_is_no_longer_failed(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    subscription = follow(first)
    set_jobs(api_settings, "failed")

    response = restart(first, subscription["id"])

    assert response.status_code == HTTPStatus.OK, response.text
    assert response.json()["id"] == subscription["id"]
    assert response.json()["first_sync_failed"] is False
    assert first_syncs_started(api_settings) == [(2, 2, 2)]
    assert run_sql(
        api_settings,
        "SELECT r.status, p.status FROM sync_history r JOIN processing_jobs p ON p.id = r.job_id"
        " ORDER BY r.started_at DESC LIMIT 1",
    ) == [("pending", "queued")]
    assert listed(first)["first_sync_failed"] is False


# C3: nothing changes when there is nothing to try again


def test_c3_a_first_sync_still_waiting_running_or_retrying_is_not_started_twice(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    subscription = follow(first)

    for status in ("queued", "running", "retry_wait"):
        set_jobs(api_settings, status)
        response = restart(first, subscription["id"])
        assert response.status_code == HTTPStatus.OK, status
        assert first_syncs_started(api_settings) == [(1, 1, 1)], status


def test_c3_a_finished_first_sync_is_not_started_again(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    subscription = follow(first)
    set_jobs(api_settings, "succeeded")
    run_sql(api_settings, "UPDATE subscriptions SET initial_sync_completed_at = now()")

    response = restart(first, subscription["id"])

    assert response.status_code == HTTPStatus.OK
    assert response.json()["initial_sync_completed_at"] is not None
    assert first_syncs_started(api_settings) == [(1, 1, 1)]


def test_c3_a_paused_subscription_is_not_synced(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    subscription = follow(first)
    set_jobs(api_settings, "failed")
    first.patch(f"/subscriptions/{subscription['id']}", json={"enabled": False})

    response = restart(first, subscription["id"])

    assert response.status_code == HTTPStatus.OK
    assert response.json()["enabled"] is False
    assert first_syncs_started(api_settings) == [(1, 1, 1)]


def test_c3_trying_again_twice_queues_one_new_first_sync(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first = two_users.first
    subscription = follow(first)
    set_jobs(api_settings, "failed")

    restart(first, subscription["id"])
    restart(first, subscription["id"])

    assert first_syncs_started(api_settings) == [(2, 2, 2)]


# C4: someone else's subscription, and requests without a signed-in user


def test_c4_another_users_subscription_answers_like_a_missing_one_and_starts_nothing(
    two_users: TwoUsers, api_settings: Settings
) -> None:
    first, second = two_users
    subscription = follow(first)
    set_jobs(api_settings, "failed")

    someone_elses = restart(second, subscription["id"])
    missing = restart(second, str(uuid.uuid4()))
    malformed = restart(second, "not-an-id")

    for response in (someone_elses, missing, malformed):
        assert response.status_code == HTTPStatus.NOT_FOUND
        assert response.json()["detail"] == "You do not follow a channel with this ID."
    assert first_syncs_started(api_settings) == [(1, 1, 1)]
    assert listed(first)["first_sync_failed"] is True
