"""WI-022 C8 (UX-017) and WI-037 C1, C2 (UX-073): each destination says what came of its latest message about a video.

Deliveries are written straight to the table, as the delivery job leaves them.
"""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.core.database import create_database_engine
from nt2w.core.settings import Settings
from nt2w.jobs.service import enqueue_job
from nt2w.jobs.tables import JobStage, JobStatus, ProcessingJob
from nt2w.notifications.history import DeliveryKind
from nt2w.notifications.service import STOPPED_UNSURE
from nt2w.notifications.tables import DeliveryStatus, NotificationDelivery
from nt2w.summaries.tables import Summary
from nt2w.videos.tables import Video
from tests.integration.conftest import SignedInUser
from tests.integration.library_support import FIRSTS, FIRSTS_CHANNEL, SHARED, TwoUserLibrary

SLACK = {
    "platform": "slack",
    "name": "Team",
    "fields": {
        "webhook_url": "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/"
        "abcdefghijklmnopqrstuvwx"
    },
}


def _add_destination(user: SignedInUser) -> uuid.UUID:
    response = user.post("/notification-destinations", json=SLACK)
    assert response.status_code == 201
    return uuid.UUID(response.json()["id"])


def _add_deliveries(
    settings: Settings,
    user: SignedInUser,
    destination_id: uuid.UUID,
    outcomes: list[tuple[str, DeliveryStatus, datetime, str | None]],
    job_status: JobStatus | None = None,
) -> None:
    """One delivery per (YouTube video ID, status, time, last error) to the destination.

    With `job_status`, each has a delivery job left in that status.
    """

    async def add() -> None:
        engine = create_database_engine(settings)
        try:
            async with AsyncSession(engine) as session, session.begin():
                for youtube_video_id, status, at, last_error in outcomes:
                    video_id, summary_id = (
                        await session.execute(
                            select(Video.id, Summary.id)
                            .outerjoin(Summary, Summary.video_id == Video.id)
                            .where(Video.youtube_video_id == youtube_video_id)
                        )
                    ).one()
                    job_id = None
                    if job_status is not None:
                        job_id = await enqueue_job(
                            session, JobStage.DELIVERY, f"delivery:{uuid.uuid4()}"
                        )
                        await session.execute(
                            update(ProcessingJob)
                            .where(ProcessingJob.id == job_id)
                            .values(status=job_status)
                        )
                    await session.execute(
                        insert(NotificationDelivery).values(
                            job_id=job_id,
                            user_id=user.id,
                            video_id=video_id,
                            destination_id=destination_id,
                            summary_id=summary_id,
                            kind=DeliveryKind.NEW,
                            status=status,
                            attempts=1,
                            updated_at=at,
                            last_error=last_error,
                        )
                    )
        finally:
            await engine.dispose()

    asyncio.run(add())


def _listed(user: SignedInUser) -> dict[str, object]:
    response = user.get("/notification-destinations")
    assert response.status_code == 200
    return {item["id"]: item["last_delivery"] for item in response.json()["items"]}


def test_c8_a_destination_shows_its_latest_sent_or_failed_message_and_nothing_before_the_first(
    api_settings: Settings, two_user_library: TwoUserLibrary
) -> None:
    first = two_user_library.first
    used = _add_destination(first)
    unused = _add_destination(first)
    now = datetime.now(UTC)
    _add_deliveries(
        api_settings,
        first,
        used,
        [
            (SHARED.youtube_video_id, DeliveryStatus.SENT, now - timedelta(hours=2), None),
            (
                FIRSTS.youtube_video_id,
                DeliveryStatus.FAILED,
                now - timedelta(hours=1),
                "Slack refused.",
            ),
        ],
    )

    listed = _listed(first)

    assert listed[str(unused)] is None
    last = listed[str(used)]
    assert isinstance(last, dict)
    assert (last["sent"], last["reason"]) == (False, "Slack refused.")


def test_c8_skipped_and_unfinished_deliveries_are_not_a_destinations_outcome(
    api_settings: Settings, two_user_library: TwoUserLibrary
) -> None:
    first = two_user_library.first
    destination = _add_destination(first)
    now = datetime.now(UTC)
    _add_deliveries(
        api_settings,
        first,
        destination,
        [
            (SHARED.youtube_video_id, DeliveryStatus.SENT, now - timedelta(hours=3), "old note"),
            (FIRSTS.youtube_video_id, DeliveryStatus.SKIPPED, now - timedelta(hours=1), "Not sent"),
        ],
    )

    last = _listed(first)[str(destination)]

    assert isinstance(last, dict)
    assert (last["sent"], last["reason"]) == (True, None)


def test_c8_another_users_deliveries_never_appear_in_the_list(
    api_settings: Settings, two_user_library: TwoUserLibrary
) -> None:
    first, second = two_user_library.first, two_user_library.second
    firsts = _add_destination(first)
    seconds = _add_destination(second)
    _add_deliveries(
        api_settings,
        first,
        firsts,
        [(SHARED.youtube_video_id, DeliveryStatus.FAILED, datetime.now(UTC), "x")],
    )

    assert _listed(second) == {str(seconds): None}


def test_c8_a_delivery_whose_job_failed_before_it_finished_is_shown_as_not_sent(
    api_settings: Settings, two_user_library: TwoUserLibrary
) -> None:
    first = two_user_library.first
    stopped = _add_destination(first)
    on_its_way = _add_destination(first)
    now = datetime.now(UTC)
    # Its worker stopped while sending, on the last attempt: nothing marked it failed.
    _add_deliveries(
        api_settings,
        first,
        stopped,
        [(SHARED.youtube_video_id, DeliveryStatus.SENDING, now, None)],
        job_status=JobStatus.FAILED,
    )
    # Still being retried: not an outcome yet.
    _add_deliveries(
        api_settings,
        first,
        on_its_way,
        [(SHARED.youtube_video_id, DeliveryStatus.PENDING, now, "Slack is busy.")],
        job_status=JobStatus.RETRY_WAIT,
    )

    listed = _listed(first)

    last = listed[str(stopped)]
    assert isinstance(last, dict)
    assert (last["sent"], last["reason"]) == (False, STOPPED_UNSURE)
    assert listed[str(on_its_way)] is None


def test_c8_a_changed_destination_is_answered_with_its_last_delivery(
    api_settings: Settings, two_user_library: TwoUserLibrary
) -> None:
    first = two_user_library.first
    destination = _add_destination(first)
    _add_deliveries(
        api_settings,
        first,
        destination,
        [(SHARED.youtube_video_id, DeliveryStatus.FAILED, datetime.now(UTC), "Slack refused.")],
    )

    response = first.patch(f"/notification-destinations/{destination}", json={"enabled": False})

    assert response.status_code == 200
    last = response.json()["last_delivery"]
    assert (last["sent"], last["reason"]) == (False, "Slack refused.")


# WI-037 C1, C2 (UX-073): the video whose message was lost, while the user may see it


def test_wi037_c1_a_failed_delivery_names_its_video_while_the_user_may_see_it(
    api_settings: Settings, two_user_library: TwoUserLibrary
) -> None:
    first = two_user_library.first
    destination = _add_destination(first)
    _add_deliveries(
        api_settings,
        first,
        destination,
        [(FIRSTS.youtube_video_id, DeliveryStatus.FAILED, datetime.now(UTC), "Slack refused.")],
    )

    listed = _listed(first)[str(destination)]
    changed = first.patch(f"/notification-destinations/{destination}", json={"enabled": False})

    expected = {"youtube_video_id": FIRSTS.youtube_video_id, "title": "Video firstsReady"}
    assert isinstance(listed, dict)
    assert listed["video"] == expected
    assert changed.json()["last_delivery"]["video"] == expected


@pytest.mark.parametrize("change", ["pause", "unfollow"])
def test_wi037_c2_the_video_is_left_out_once_the_user_may_no_longer_see_it(
    api_settings: Settings, two_user_library: TwoUserLibrary, change: str
) -> None:
    first = two_user_library.first
    destination = _add_destination(first)
    _add_deliveries(
        api_settings,
        first,
        destination,
        [(FIRSTS.youtube_video_id, DeliveryStatus.FAILED, datetime.now(UTC), "Slack refused.")],
    )
    subscription = two_user_library.subscription(first, FIRSTS_CHANNEL)
    if change == "pause":
        response = first.patch(f"/subscriptions/{subscription}", json={"enabled": False})
        assert response.status_code == 200
    else:
        assert first.delete(f"/subscriptions/{subscription}").status_code == 204

    listed = _listed(first)[str(destination)]
    changed = first.patch(f"/notification-destinations/{destination}", json={"enabled": False})

    # The failure is still the user's to know about; only the video is hidden.
    assert isinstance(listed, dict)
    assert (listed["sent"], listed["reason"], listed["video"]) == (False, "Slack refused.", None)
    assert changed.json()["last_delivery"]["video"] is None
