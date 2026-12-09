"""WI-026 C1, C2 and C4: the Admin jobs overview and the metrics, for administrators and a configured token only."""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families
from pydantic import SecretStr
from sqlalchemy import func, insert, update

from nt2w.accounts.tables import User, UserStatus
from nt2w.core.settings import Settings
from nt2w.jobs.tables import JobStage, JobStatus
from nt2w.main import create_app
from nt2w.operations.heartbeats import SCHEDULER, record_heartbeat
from nt2w.operations.tables import Alert
from tests.integration.conftest import FakeChannelResolver, FakePlatforms, SignedInUser, TwoUsers
from tests.integration.notifications.support import Sessions
from tests.integration.operations.support import (
    ERROR_TEXT_MARKER,
    add_job,
    sign_in_administrator,
)

# Made up for these tests; gitleaks allows this form.
METRICS_TOKEN = "example-metrics-token-0123456789abcdef"


@pytest.fixture
def administrator(api_settings: Settings, api_client: TestClient) -> SignedInUser:
    return sign_in_administrator(api_settings, api_client)


@pytest.fixture
def client_with_token(
    api_settings: Settings, channel_resolver: FakeChannelResolver, fake_platforms: FakePlatforms
) -> Iterator[TestClient]:
    """The API with NT2W_METRICS_TOKEN set."""
    settings = api_settings.model_copy(update={"metrics_token": SecretStr(METRICS_TOKEN)})
    app = create_app(
        settings,
        channel_resolver=channel_resolver,
        notification_transport=fake_platforms.transport,
    )
    with TestClient(app) as client:
        yield client


async def add_jobs_in_every_state(sessions: Sessions) -> None:
    transcription = JobStage.PROCESS_VIDEO
    await add_job(sessions, transcription, JobStatus.QUEUED, ago=timedelta(minutes=30))
    await add_job(sessions, transcription, JobStatus.QUEUED, ago=timedelta(minutes=5))
    await add_job(sessions, transcription, JobStatus.RETRY_WAIT, ago=timedelta(minutes=10))
    await add_job(sessions, transcription, JobStatus.RUNNING, ago=timedelta(minutes=2))
    summary = JobStage.SUMMARISE_VIDEO
    await add_job(sessions, summary, JobStatus.SUCCEEDED, ago=timedelta(hours=1))
    await add_job(sessions, summary, JobStatus.SUCCEEDED, ago=timedelta(hours=2), attempts=3)
    await add_job(sessions, summary, JobStatus.SUCCEEDED, ago=timedelta(hours=25))
    await add_job(
        sessions,
        summary,
        JobStatus.FAILED,
        ago=timedelta(hours=3),
        attempts=5,
        error_class="SummaryFailed",
    )


async def add_alerts(sessions: Sessions) -> None:
    async with sessions.begin() as session:
        await session.execute(
            insert(Alert).values(
                condition="disk_free", subject="/", message="Disk space is low at /: 3.0% free."
            )
        )
        await session.execute(
            insert(Alert).values(
                condition="queue_wait",
                subject="delivery",
                message="Cleared long ago.",
                resolved_at=func.now(),
            )
        )


def by_stage(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {row["stage"]: row for row in rows}


@pytest.mark.parametrize("path", ["/admin/jobs", "/metrics"])
def test_c2_nobody_signed_in_is_refused(api_client: TestClient, path: str) -> None:
    response = api_client.get(path)

    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


@pytest.mark.parametrize("path", ["/admin/jobs", "/metrics"])
def test_c2_an_ordinary_user_is_not_permitted(two_users: TwoUsers, path: str) -> None:
    response = two_users.first.get(path)

    assert response.status_code == 403
    assert response.json()["code"] == "not_permitted"


# The metrics route checks the session by hand rather than through `Depends`,
# so the account's state is tested on both routes.
@pytest.mark.parametrize("path", ["/admin/jobs", "/metrics"])
async def test_c2_a_suspended_administrators_session_is_refused(
    sessions: Sessions, administrator: SignedInUser, path: str
) -> None:
    async with sessions.begin() as session:
        await session.execute(
            update(User).where(User.id == administrator.id).values(status=UserStatus.SUSPENDED)
        )

    response = administrator.get(path)

    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


@pytest.mark.parametrize("path", ["/admin/jobs", "/metrics"])
async def test_c2_an_administrator_who_must_change_their_password_is_refused(
    sessions: Sessions, administrator: SignedInUser, path: str
) -> None:
    async with sessions.begin() as session:
        await session.execute(
            update(User).where(User.id == administrator.id).values(must_change_password=True)
        )

    response = administrator.get(path)

    assert response.status_code == 403
    assert response.json()["code"] == "password_change_required"


async def test_c1_an_administrator_sees_queues_outcomes_heartbeat_failures_and_open_alerts(
    sessions: Sessions, administrator: SignedInUser
) -> None:
    await add_jobs_in_every_state(sessions)
    await add_alerts(sessions)

    response = administrator.get("/admin/jobs")

    assert response.status_code == 200
    overview = response.json()
    queues = by_stage(overview["queues"])
    # Every stage but the no-op, with or without jobs.
    assert set(queues) == {"discovery", "process_video", "summarise_video", "delivery"}
    transcription = queues["process_video"]
    assert (transcription["waiting"], transcription["waiting_to_retry"]) == (3, 1)
    assert transcription["running"] == 1
    assert 30 * 60 <= transcription["oldest_due_seconds"] < 35 * 60
    assert queues["summarise_video"]["waiting"] == 0
    assert queues["summarise_video"]["oldest_due_seconds"] is None

    assert overview["window_hours"] == 24
    summary = by_stage(overview["outcomes"])["summarise_video"]
    assert (summary["succeeded"], summary["failed"], summary["retried"]) == (2, 1, 2)

    [failed] = overview["failed_jobs"]
    assert (failed["stage"], failed["error_class"], failed["attempts"]) == (
        "summarise_video",
        "SummaryFailed",
        5,
    )

    assert overview["scheduler"] == {
        "last_beat_at": None,
        "age_seconds": None,
        "is_stale": True,
        "stale_after_minutes": 10,
    }

    [alert] = overview["alerts"]
    assert (alert["condition"], alert["subject"]) == ("disk_free", "/")
    assert alert["message"] == "Disk space is low at /: 3.0% free."
    assert alert["notified_at"] is None


async def test_c1_the_latest_twenty_failed_jobs_are_shown_newest_first_without_the_no_op_stage(
    sessions: Sessions, administrator: SignedInUser
) -> None:
    for hours_ago in range(1, 22):
        await add_job(
            sessions,
            JobStage.DELIVERY,
            JobStatus.FAILED,
            ago=timedelta(hours=hours_ago),
            error_class=f"Failed{hours_ago}HoursAgo",
        )
    await add_job(sessions, JobStage.NOOP, JobStatus.FAILED, error_class="NoOpFailed")

    failed_jobs = administrator.get("/admin/jobs").json()["failed_jobs"]

    assert [job["error_class"] for job in failed_jobs] == [
        f"Failed{hours_ago}HoursAgo" for hours_ago in range(1, 21)
    ]
    finished = [job["finished_at"] for job in failed_jobs]
    assert finished == sorted(finished, reverse=True)


async def test_c1_a_recent_heartbeat_is_not_stale(
    sessions: Sessions, administrator: SignedInUser
) -> None:
    async with sessions.begin() as session:
        await record_heartbeat(session, SCHEDULER)

    scheduler = administrator.get("/admin/jobs").json()["scheduler"]

    assert scheduler["last_beat_at"] is not None
    assert 0 <= scheduler["age_seconds"] < 60
    assert scheduler["is_stale"] is False


async def test_c2_the_overview_carries_no_error_text_and_no_email(
    sessions: Sessions, administrator: SignedInUser
) -> None:
    await add_jobs_in_every_state(sessions)

    body = administrator.get("/admin/jobs").text

    assert ERROR_TEXT_MARKER not in body
    assert "@example.org" not in body


async def test_c4_an_administrator_reads_the_metrics_in_the_prometheus_text_format(
    sessions: Sessions, administrator: SignedInUser
) -> None:
    await add_jobs_in_every_state(sessions)
    await add_alerts(sessions)

    response = administrator.get("/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["cache-control"] == "no-store"
    assert ERROR_TEXT_MARKER not in response.text
    samples = {
        (sample.name, tuple(sorted(sample.labels.items()))): sample.value
        for family in text_string_to_metric_families(response.text)
        for sample in family.samples
    }
    assert samples[("nt2w_jobs_waiting", (("stage", "process_video"),))] == 3
    assert samples[("nt2w_jobs_running", (("stage", "process_video"),))] == 1
    assert samples[("nt2w_job_oldest_due_seconds", (("stage", "process_video"),))] >= 30 * 60
    assert samples[("nt2w_job_oldest_due_seconds", (("stage", "delivery"),))] == 0
    finished = "nt2w_jobs_finished_24h"
    assert samples[(finished, (("outcome", "succeeded"), ("stage", "summarise_video")))] == 2
    assert samples[(finished, (("outcome", "failed"), ("stage", "summarise_video")))] == 1
    assert samples[("nt2w_jobs_retried_24h", (("stage", "summarise_video"),))] == 2
    assert samples[("nt2w_scheduler_heartbeat_age_seconds", ())] == float("inf")
    assert samples[("nt2w_alerts_open", (("condition", "disk_free"),))] == 1
    assert samples[("nt2w_alerts_open", (("condition", "queue_wait"),))] == 0


def test_c4_the_configured_token_reads_the_metrics(client_with_token: TestClient) -> None:
    response = client_with_token.get(
        "/metrics", headers={"authorization": f"Bearer {METRICS_TOKEN}"}
    )

    assert response.status_code == 200
    assert "nt2w_jobs_waiting" in response.text


@pytest.mark.parametrize(
    "authorization",
    [
        f"Bearer {METRICS_TOKEN}x",
        f"Bearer {METRICS_TOKEN[:-1]}",
        f"bearer{METRICS_TOKEN}",
        f"Basic {METRICS_TOKEN}",
        "Bearer ",
        METRICS_TOKEN,
    ],
)
def test_c4_a_wrong_or_malformed_token_is_refused(
    client_with_token: TestClient, authorization: str
) -> None:
    response = client_with_token.get("/metrics", headers={"authorization": authorization})

    assert response.status_code == 401
    assert METRICS_TOKEN not in response.text


def test_c4_with_no_token_configured_a_bearer_token_reads_nothing(api_client: TestClient) -> None:
    response = api_client.get("/metrics", headers={"authorization": f"Bearer {METRICS_TOKEN}"})

    assert response.status_code == 401


def test_c4_a_wrong_token_is_refused_even_with_an_administrators_session(
    client_with_token: TestClient, api_settings: Settings
) -> None:
    """A token that was given is checked; the session does not rescue a wrong one."""
    administrator = sign_in_administrator(api_settings, client_with_token)

    response = administrator.get("/metrics", headers={"authorization": "Bearer wrong"})

    assert response.status_code == 401
