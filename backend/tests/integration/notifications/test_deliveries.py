"""WI-022: deliveries are created for who may see a video, sent once each, retried alone, and re-checked before sending.

AC-19, AC-20, AC-22 and AC-32, and the failure cases of C1 to C5: a repeated
job, a crash after the platform took the message, permanent and retryable
failures, a user who may not see the video, and the history policy.
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from cryptography.fernet import Fernet
from pydantic import HttpUrl, SecretStr, TypeAdapter
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError

from nt2w.accounts.tables import User, UserStatus
from nt2w.channels.tables import Subscription
from nt2w.core.settings import JobSettings
from nt2w.discovery.windows import SyncWindow
from nt2w.jobs.service import Lease, claim_job, reclaim_expired_leases
from nt2w.jobs.tables import JobStage, JobStatus, ProcessingJob
from nt2w.jobs.worker import SaveResult, run_job
from nt2w.notifications.credentials import CredentialCipher
from nt2w.notifications.deliveries import SENT_AGAIN, deliver, enqueue_deliveries
from nt2w.notifications.history import DeliveryKind
from nt2w.notifications.platforms import Platform
from nt2w.notifications.tables import (
    DeliveryStatus,
    NotificationDelivery,
    NotificationDestination,
)
from nt2w.summaries.tables import Summary
from tests.integration.jobs.harness import age_lease, load_job, make_due
from tests.integration.library_support import add_channel
from tests.integration.notifications.support import (
    Library,
    Platforms,
    Sessions,
    add_destination,
    add_summarised_video,
    add_user,
    deliveries_of,
    delivery_to,
    enqueue,
    follow,
    run_delivery,
)


async def _shared_video(sessions: Sessions, library: Library) -> uuid.UUID:
    return await add_summarised_video(sessions, library.shared_channel, "sharedVideo")


async def _job_of(sessions: Sessions, video_id: uuid.UUID, destination_id: uuid.UUID) -> uuid.UUID:
    delivery = await delivery_to(sessions, video_id, destination_id)
    assert delivery.job_id is not None
    return delivery.job_id


async def _count_jobs(sessions: Sessions, stage: JobStage) -> int:
    async with sessions() as session:
        return await session.scalar(select(func.count()).where(ProcessingJob.stage == stage)) or 0


# C1: one delivery per user, video and destination; a repeated job sends nothing


async def test_c1_enqueuing_twice_creates_one_delivery_per_user_video_and_destination(
    sessions: Sessions, library: Library
) -> None:
    video_id = await _shared_video(sessions, library)

    first_call = await enqueue(sessions, video_id)
    second_call = await enqueue(sessions, video_id)

    assert (first_call, second_call) == (3, 0)
    deliveries = await deliveries_of(sessions, video_id)
    assert sorted((d.user_id, d.destination_id) for d in deliveries) == sorted(
        [
            (library.first, library.destinations[(library.first, Platform.TELEGRAM)]),
            (library.first, library.destinations[(library.first, Platform.SLACK)]),
            (library.second, library.destinations[(library.second, Platform.GOOGLE_CHAT)]),
        ]
    )
    assert all(d.status == DeliveryStatus.PENDING and d.job_id for d in deliveries)
    assert await _count_jobs(sessions, JobStage.DELIVERY) == 3


async def test_c1_a_video_without_a_summary_gets_no_delivery(
    sessions: Sessions, library: Library
) -> None:
    video_id = await _shared_video(sessions, library)
    async with sessions.begin() as session:
        await session.execute(delete(Summary).where(Summary.video_id == video_id))

    assert await enqueue(sessions, video_id) == 0


async def test_c1_a_repeated_job_sends_nothing_more(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
) -> None:
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    job_id = await _job_of(
        sessions, video_id, library.destinations[(library.first, Platform.SLACK)]
    )

    await run_delivery(sessions, job_settings, cipher, platforms, job_id)
    # The same message again: the job is finished and cannot be claimed.
    await run_delivery(sessions, job_settings, cipher, platforms, job_id)
    # Even a job somehow queued again finds its delivery finished.
    async with sessions.begin() as session:
        await session.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id)
            .values(status=JobStatus.QUEUED, available_at=func.now())
        )
    await run_delivery(sessions, job_settings, cipher, platforms, job_id)

    assert len(platforms.sent_to(Platform.SLACK)) == 1
    delivery = await delivery_to(
        sessions, video_id, library.destinations[(library.first, Platform.SLACK)]
    )
    assert (delivery.status, delivery.attempts) == (DeliveryStatus.SENT, 1)
    assert delivery.sent_at is not None


async def test_c1_a_destination_is_not_removed_under_the_transaction_that_creates_deliveries(
    sessions: Sessions, library: Library
) -> None:
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    destination = library.destinations[(library.first, Platform.SLACK)]

    async with sessions.begin() as creating:
        # Called again: nothing new to insert, yet it still locks the destinations it read.
        assert await enqueue_deliveries(creating, video_id) == 0
        with pytest.raises(DBAPIError, match="lock"):
            async with sessions.begin() as removing:
                await removing.execute(text("SET LOCAL lock_timeout = '200ms'"))
                await removing.execute(
                    delete(NotificationDestination).where(NotificationDestination.id == destination)
                )

    async with sessions.begin() as removing:
        await removing.execute(
            delete(NotificationDestination).where(NotificationDestination.id == destination)
        )
    assert len(await deliveries_of(sessions, video_id)) == 2


# AC-19: two users, one processed video, independent deliveries, nothing reprocessed


async def test_ac19_two_users_following_a_processed_video_each_get_their_own_deliveries(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
) -> None:
    video_id = await _shared_video(sessions, library)
    processing_jobs_before = await _count_jobs(sessions, JobStage.PROCESS_VIDEO)

    await enqueue(sessions, video_id)
    for delivery in await deliveries_of(sessions, video_id):
        assert delivery.job_id is not None
        await run_delivery(sessions, job_settings, cipher, platforms, delivery.job_id)

    assert len(platforms.sent_to(Platform.TELEGRAM)) == 1
    assert len(platforms.sent_to(Platform.SLACK)) == 1
    assert len(platforms.sent_to(Platform.GOOGLE_CHAT)) == 1
    assert {d.status for d in await deliveries_of(sessions, video_id)} == {DeliveryStatus.SENT}
    # The transcript and summary were reused: no processing job, no second summary.
    assert await _count_jobs(sessions, JobStage.PROCESS_VIDEO) == processing_jobs_before
    async with sessions() as session:
        summaries = await session.scalar(select(func.count()).where(Summary.video_id == video_id))
    assert summaries == 1


async def test_ac19_a_user_who_follows_later_gets_only_their_own_new_deliveries(
    sessions: Sessions, library: Library, cipher: CredentialCipher
) -> None:
    video_id = await add_summarised_video(sessions, library.other_channel, "otherVideo1")
    assert await enqueue(sessions, video_id) == 2  # first's Telegram and Slack

    await follow(sessions, library.second, library.other_channel)

    assert await enqueue(sessions, video_id) == 1  # second's Google Chat, and nothing else
    assert len(await deliveries_of(sessions, video_id)) == 3


# C4: only users who may see the video, and only their own destinations


async def test_c4_a_user_who_does_not_follow_the_channel_gets_nothing(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
) -> None:
    video_id = await add_summarised_video(sessions, library.other_channel, "otherVideo1")

    await enqueue(sessions, video_id)
    for delivery in await deliveries_of(sessions, video_id):
        assert delivery.job_id is not None
        await run_delivery(sessions, job_settings, cipher, platforms, delivery.job_id)

    assert {d.user_id for d in await deliveries_of(sessions, video_id)} == {library.first}
    assert platforms.sent_to(Platform.GOOGLE_CHAT) == []
    assert len(platforms.requests) == 2


@pytest.mark.parametrize("change", ["paused", "suspended", "destination_off"])
async def test_c4_who_may_not_see_the_video_when_it_is_summarised_gets_no_delivery(
    sessions: Sessions, library: Library, change: str
) -> None:
    video_id = await _shared_video(sessions, library)
    async with sessions.begin() as session:
        if change == "paused":
            await session.execute(
                update(Subscription)
                .where(
                    Subscription.id
                    == library.subscriptions[(library.second, library.shared_channel)]
                )
                .values(enabled=False)
            )
        elif change == "suspended":
            await session.execute(
                update(User).where(User.id == library.second).values(status=UserStatus.SUSPENDED)
            )
        else:
            await session.execute(
                update(NotificationDestination)
                .where(NotificationDestination.user_id == library.second)
                .values(enabled=False)
            )

    await enqueue(sessions, video_id)

    assert {d.user_id for d in await deliveries_of(sessions, video_id)} == {library.first}


# AC-20: one destination fails, only it is retried


async def test_ac20_telegram_succeeds_and_slack_fails_so_only_slack_is_retried(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
) -> None:
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    telegram = library.destinations[(library.first, Platform.TELEGRAM)]
    slack = library.destinations[(library.first, Platform.SLACK)]
    telegram_job = await _job_of(sessions, video_id, telegram)
    slack_job = await _job_of(sessions, video_id, slack)
    platforms.answers["hooks.slack.com"] = httpx2.Response(503, text="busy")

    await run_delivery(sessions, job_settings, cipher, platforms, telegram_job)
    await run_delivery(sessions, job_settings, cipher, platforms, slack_job)

    assert (await load_job(sessions, telegram_job)).status == JobStatus.SUCCEEDED
    assert (await load_job(sessions, slack_job)).status == JobStatus.RETRY_WAIT
    failed = await delivery_to(sessions, video_id, slack)
    assert failed.status == DeliveryStatus.PENDING
    assert failed.last_error is not None and "503" in failed.last_error

    del platforms.answers["hooks.slack.com"]
    await make_due(sessions, slack_job)
    await run_delivery(sessions, job_settings, cipher, platforms, slack_job)
    await run_delivery(sessions, job_settings, cipher, platforms, telegram_job)

    assert len(platforms.sent_to(Platform.TELEGRAM)) == 1
    assert len(platforms.sent_to(Platform.SLACK)) == 2
    retried = await delivery_to(sessions, video_id, slack)
    assert (retried.status, retried.attempts) == (DeliveryStatus.SENT, 2)
    assert await _count_jobs(sessions, JobStage.PROCESS_VIDEO) == 1


# AC-22: eligibility is checked again just before sending


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("destination_off", "destination was turned off"),
        ("paused", "channel was paused or unfollowed"),
        ("unfollowed", "channel was paused or unfollowed"),
        ("suspended", "account is not active"),
    ],
)
async def test_ac22_a_change_while_the_job_is_queued_stops_the_send_and_is_recorded(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
    change: str,
    reason: str,
) -> None:
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    destination = library.destinations[(library.second, Platform.GOOGLE_CHAT)]
    job_id = await _job_of(sessions, video_id, destination)
    subscription = library.subscriptions[(library.second, library.shared_channel)]
    async with sessions.begin() as session:
        if change == "destination_off":
            await session.execute(
                update(NotificationDestination)
                .where(NotificationDestination.id == destination)
                .values(enabled=False)
            )
        elif change == "paused":
            await session.execute(
                update(Subscription).where(Subscription.id == subscription).values(enabled=False)
            )
        elif change == "unfollowed":
            await session.execute(delete(Subscription).where(Subscription.id == subscription))
        else:
            await session.execute(
                update(User).where(User.id == library.second).values(status=UserStatus.SUSPENDED)
            )

    await run_delivery(sessions, job_settings, cipher, platforms, job_id)

    assert platforms.requests == []
    skipped = await delivery_to(sessions, video_id, destination)
    assert skipped.status == DeliveryStatus.SKIPPED
    assert skipped.last_error is not None and reason in skipped.last_error
    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED


async def test_ac22_a_destination_removed_while_the_job_is_queued_gets_nothing(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
) -> None:
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    destination = library.destinations[(library.second, Platform.GOOGLE_CHAT)]
    job_id = await _job_of(sessions, video_id, destination)
    async with sessions.begin() as session:
        await session.execute(
            delete(NotificationDestination).where(NotificationDestination.id == destination)
        )

    await run_delivery(sessions, job_settings, cipher, platforms, job_id)

    assert platforms.requests == []
    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED


# C2: a crash after the platform took the message: at least once, and said so


async def test_c2_a_crash_after_sending_sends_again_and_records_that_it_may_be_twice(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
) -> None:
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    destination = library.destinations[(library.first, Platform.TELEGRAM)]
    job_id = await _job_of(sessions, video_id, destination)
    async with sessions.begin() as session:
        lease = await claim_job(session, job_id, job_settings)
    assert lease is not None

    # The platform takes the message; the worker dies before saving the outcome.
    save_sent = await deliver(sessions, job_settings, cipher, lease, transport=platforms.transport)
    assert save_sent is not None
    in_between = await delivery_to(sessions, video_id, destination)
    assert in_between.status == DeliveryStatus.SENDING
    await age_lease(sessions, job_id)
    async with sessions.begin() as session:
        assert await reclaim_expired_leases(session, job_settings) == 1
    await make_due(sessions, job_id)

    await run_delivery(sessions, job_settings, cipher, platforms, job_id)

    assert len(platforms.sent_to(Platform.TELEGRAM)) == 2
    delivery = await delivery_to(sessions, video_id, destination)
    assert (delivery.status, delivery.attempts) == (DeliveryStatus.SENT, 2)
    assert delivery.last_error == SENT_AGAIN
    assert (await load_job(sessions, job_id)).status == JobStatus.SUCCEEDED


async def test_c2_a_worker_that_lost_its_job_cannot_record_the_send(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
) -> None:
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    destination = library.destinations[(library.first, Platform.TELEGRAM)]
    job_id = await _job_of(sessions, video_id, destination)

    async def lose_the_job_then_deliver(lease: Lease) -> SaveResult | None:
        await age_lease(sessions, job_id)
        async with sessions.begin() as session:
            await reclaim_expired_leases(session, job_settings)
        return await deliver(sessions, job_settings, cipher, lease, transport=platforms.transport)

    await run_job(sessions, job_settings, job_id, lose_the_job_then_deliver)

    # The stale worker was refused before it sent anything.
    assert platforms.requests == []
    assert (await delivery_to(sessions, video_id, destination)).status == DeliveryStatus.PENDING


# C3: permanent and retryable failures, and the platform's request to wait


async def test_c3_a_permanent_refusal_fails_the_delivery_and_its_job_at_once(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
) -> None:
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    destination = library.destinations[(library.first, Platform.TELEGRAM)]
    job_id = await _job_of(sessions, video_id, destination)
    platforms.answers["api.telegram.org"] = httpx2.Response(
        400, json={"ok": False, "description": "Bad Request: chat not found"}
    )

    await run_delivery(sessions, job_settings, cipher, platforms, job_id)

    delivery = await delivery_to(sessions, video_id, destination)
    assert delivery.status == DeliveryStatus.FAILED
    assert delivery.last_error is not None and "chat not found" in delivery.last_error
    assert "AAExample" not in delivery.last_error
    job = await load_job(sessions, job_id)
    assert job.status == JobStatus.FAILED
    assert job.attempts == 1


async def test_c3_a_retryable_failure_is_retried_until_the_attempts_run_out(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
) -> None:
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    destination = library.destinations[(library.first, Platform.SLACK)]
    job_id = await _job_of(sessions, video_id, destination)
    platforms.answers["hooks.slack.com"] = httpx2.Response(500)

    for _ in range(job_settings.job_max_attempts):
        await run_delivery(sessions, job_settings, cipher, platforms, job_id)
        await make_due(sessions, job_id)
    await run_delivery(sessions, job_settings, cipher, platforms, job_id)

    assert len(platforms.sent_to(Platform.SLACK)) == job_settings.job_max_attempts
    delivery = await delivery_to(sessions, video_id, destination)
    assert (delivery.status, delivery.attempts) == (
        DeliveryStatus.FAILED,
        job_settings.job_max_attempts,
    )
    # Nothing is left for the person to try: NT2W says it has stopped.
    assert delivery.last_error == (
        f"Slack is busy or failing (HTTP 500). NT2W tried {job_settings.job_max_attempts} "
        "times and has stopped trying."
    )
    assert (await load_job(sessions, job_id)).status == JobStatus.FAILED


async def test_c3_a_delivery_saved_as_failed_fails_its_job_if_the_job_was_not_failed_with_it(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
) -> None:
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    destination = library.destinations[(library.first, Platform.SLACK)]
    job_id = await _job_of(sessions, video_id, destination)
    # As left by a worker that saved the refusal, then stopped before failing its job.
    async with sessions.begin() as session:
        await session.execute(
            update(NotificationDelivery)
            .where(NotificationDelivery.job_id == job_id)
            .values(status=DeliveryStatus.FAILED, attempts=1, last_error="Slack refused.")
        )

    await run_delivery(sessions, job_settings, cipher, platforms, job_id)

    assert platforms.requests == []
    job = await load_job(sessions, job_id)
    assert job.status == JobStatus.FAILED
    assert job.last_error is not None and job.last_error.endswith("Slack refused.")


async def test_c3_telegrams_retry_after_in_its_body_delays_the_retry(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
) -> None:
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    job_id = await _job_of(
        sessions, video_id, library.destinations[(library.first, Platform.TELEGRAM)]
    )
    platforms.answers["api.telegram.org"] = httpx2.Response(
        429, json={"ok": False, "error_code": 429, "parameters": {"retry_after": 600}}
    )

    await run_delivery(sessions, job_settings, cipher, platforms, job_id)

    job = await load_job(sessions, job_id)
    assert job.status == JobStatus.RETRY_WAIT
    assert job.claimed_at is not None
    # The usual backoff here is a second; Telegram asked for ten minutes.
    assert job.available_at >= job.claimed_at + timedelta(seconds=600)


async def test_c3_credentials_unreadable_under_another_key_fail_without_sending(
    sessions: Sessions, library: Library, job_settings: JobSettings, platforms: Platforms
) -> None:
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    destination = library.destinations[(library.first, Platform.SLACK)]
    job_id = await _job_of(sessions, video_id, destination)
    other_key = CredentialCipher(SecretStr(Fernet.generate_key().decode()))

    await run_delivery(sessions, job_settings, other_key, platforms, job_id)

    assert platforms.requests == []
    delivery = await delivery_to(sessions, video_id, destination)
    assert delivery.status == DeliveryStatus.FAILED
    assert delivery.last_error is not None and "notification key" in delivery.last_error


# C5: the history policy (ADR-0018)


async def test_c5_the_history_policy_holds_back_older_videos_and_lets_the_rest_through(
    sessions: Sessions, job_settings: JobSettings, cipher: CredentialCipher, platforms: Platforms
) -> None:
    now = datetime.now(UTC)
    user = await add_user(sessions, "follower")
    async with sessions.begin() as session:
        channel = await add_channel(session, "UChistorychannel00000000")
    await follow(
        sessions, user, channel, SyncWindow(now - timedelta(days=2), now - timedelta(hours=1))
    )
    await add_destination(sessions, cipher, user, Platform.SLACK)
    videos = {
        DeliveryKind.HISTORICAL: await add_summarised_video(
            sessions, channel, "historical1", now - timedelta(days=30)
        ),
        DeliveryKind.INITIAL: await add_summarised_video(
            sessions, channel, "initialVid1", now - timedelta(days=1)
        ),
        DeliveryKind.NEW: await add_summarised_video(
            sessions, channel, "newVideo001", now - timedelta(minutes=5)
        ),
    }

    statuses = {}
    for kind, video_id in videos.items():
        await enqueue(sessions, video_id)
        (delivery,) = await deliveries_of(sessions, video_id)
        assert delivery.kind == kind
        assert delivery.job_id is not None
        await run_delivery(sessions, job_settings, cipher, platforms, delivery.job_id)
        (delivery,) = await deliveries_of(sessions, video_id)
        statuses[kind] = delivery.status

    assert statuses == {
        DeliveryKind.HISTORICAL: DeliveryStatus.SKIPPED,
        DeliveryKind.INITIAL: DeliveryStatus.SENT,
        DeliveryKind.NEW: DeliveryStatus.SENT,
    }
    assert len(platforms.requests) == 2


@pytest.mark.parametrize(
    ("notify_initial_sync", "notify_historical", "sent"),
    [(False, False, {DeliveryKind.NEW}), (True, True, set(DeliveryKind))],
)
async def test_c5_both_switches_change_what_is_sent(
    sessions: Sessions,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
    notify_initial_sync: bool,
    notify_historical: bool,
    sent: set[DeliveryKind],
) -> None:
    settings = job_settings.model_copy(
        update={"notify_initial_sync": notify_initial_sync, "notify_historical": notify_historical}
    )
    now = datetime.now(UTC)
    user = await add_user(sessions, "follower")
    async with sessions.begin() as session:
        channel = await add_channel(session, "UChistorychannel00000000")
    await follow(
        sessions, user, channel, SyncWindow(now - timedelta(days=2), now - timedelta(hours=1))
    )
    await add_destination(sessions, cipher, user, Platform.SLACK)
    published = {
        DeliveryKind.HISTORICAL: now - timedelta(days=30),
        DeliveryKind.INITIAL: now - timedelta(days=1),
        DeliveryKind.NEW: now - timedelta(minutes=5),
    }

    sent_kinds = set()
    for number, (kind, published_at) in enumerate(published.items()):
        video_id = await add_summarised_video(
            sessions, channel, f"policyVid{number:02d}", published_at
        )
        await enqueue(sessions, video_id)
        (delivery,) = await deliveries_of(sessions, video_id)
        assert delivery.job_id is not None
        await run_delivery(sessions, settings, cipher, platforms, delivery.job_id)
        (delivery,) = await deliveries_of(sessions, video_id)
        if delivery.status == DeliveryStatus.SENT:
            sent_kinds.add(kind)

    assert sent_kinds == sent


async def test_wi033_c2_the_message_says_when_a_video_is_earlier_and_not_new(
    sessions: Sessions, job_settings: JobSettings, cipher: CredentialCipher, platforms: Platforms
) -> None:
    settings = job_settings.model_copy(
        update={"notify_initial_sync": True, "notify_historical": True}
    )
    now = datetime.now(UTC)
    user = await add_user(sessions, "follower")
    async with sessions.begin() as session:
        channel = await add_channel(session, "UChistorychannel00000000")
    await follow(
        sessions, user, channel, SyncWindow(now - timedelta(days=2), now - timedelta(hours=1))
    )
    await add_destination(sessions, cipher, user, Platform.SLACK)
    published = {
        DeliveryKind.HISTORICAL: now - timedelta(days=30),
        DeliveryKind.INITIAL: now - timedelta(days=1),
        DeliveryKind.NEW: now - timedelta(minutes=5),
    }

    first_lines = {}
    for number, (kind, published_at) in enumerate(published.items()):
        video_id = await add_summarised_video(
            sessions, channel, f"earlierV{number:03d}", published_at
        )
        await enqueue(sessions, video_id)
        (delivery,) = await deliveries_of(sessions, video_id)
        assert delivery.kind == kind
        assert delivery.job_id is not None
        await run_delivery(sessions, settings, cipher, platforms, delivery.job_id)
        first_lines[kind] = platforms.sent_to(Platform.SLACK)[-1].splitlines()[0]

    assert first_lines[DeliveryKind.HISTORICAL].startswith("Earlier video, published ")
    assert first_lines[DeliveryKind.INITIAL].startswith("Earlier video, published ")
    assert first_lines[DeliveryKind.NEW].startswith("Video earlierV002 · ")


# AC-32: the message links to NT2W when the public address is set


@pytest.mark.parametrize("public_url", [None, "https://nt2w.example/"])
async def test_ac32_the_sent_message_links_to_the_video_page_only_with_a_public_address(
    sessions: Sessions,
    library: Library,
    job_settings: JobSettings,
    cipher: CredentialCipher,
    platforms: Platforms,
    public_url: str | None,
) -> None:
    settings = job_settings.model_copy(
        update={
            "public_url": None
            if public_url is None
            else TypeAdapter(HttpUrl).validate_python(public_url)
        }
    )
    video_id = await _shared_video(sessions, library)
    await enqueue(sessions, video_id)
    job_id = await _job_of(
        sessions, video_id, library.destinations[(library.first, Platform.TELEGRAM)]
    )

    await run_delivery(sessions, settings, cipher, platforms, job_id)

    (text,) = platforms.sent_to(Platform.TELEGRAM)
    assert text.startswith("Video sharedVideo · Channel shared\nSummary of sharedVideo.")
    assert "Watch on YouTube: https://www.youtube.com/watch?v=sharedVideo" in text
    # WI-033 C3: the video's length reaches the message.
    assert "\n10 min, published " in text
    if public_url is None:
        assert text.endswith("More in NT2W: the full summary and the transcript.")
        assert "nt2w.example" not in text
    else:
        assert text.endswith(
            "Read the full summary in NT2W: https://nt2w.example/videos/sharedVideo"
        )
    # No part of the bot token reaches the message.
    assert "AAExample" not in json.dumps(text)
