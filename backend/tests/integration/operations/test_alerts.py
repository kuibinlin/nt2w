"""WI-026 C6 to C11: alerts are raised once, sent once to administrators, re-sent only when due, and resolved (ADR-0021).

The conditions here are switches the test turns on and off, except where a
real condition shows what a message may carry. Every message goes to a fake
platform; nothing leaves this machine.
"""

import asyncio
from pathlib import Path

import httpx2
import pytest
from pydantic import HttpUrl, SecretStr
from sqlalchemy import func, select, update

from nt2w.accounts.tables import UserRole, UserStatus
from nt2w.core.settings import Settings
from nt2w.jobs.tables import JobStage, JobStatus
from nt2w.notifications.credentials import CredentialCipher
from nt2w.notifications.platforms import Platform
from nt2w.notifications.tables import NotificationDestination
from nt2w.operations.alerts import HEALTH_CHECK_LOCK_KEY, check_alerts
from nt2w.operations.conditions import (
    CheckContext,
    DiskUsage,
    Finding,
    accounts_waiting,
    stage_failures,
)
from tests.integration.notifications.support import (
    FIELDS,
    HOSTS,
    Platforms,
    Sessions,
    add_destination,
)
from tests.integration.operations.support import (
    ERROR_TEXT_MARKER,
    add_account,
    add_job,
    alerts,
    notified_long_ago,
    seen_long_ago,
)


class Switch:
    """A condition the test sets: it finds whatever `findings` holds."""

    def __init__(self) -> None:
        self.findings: list[Finding] = []

    async def __call__(self, context: CheckContext) -> list[Finding]:
        return list(self.findings)


def no_disk(path: Path) -> DiskUsage:
    raise AssertionError("no condition in these tests reads the disk")


DISK_FULL = Finding("/", "Disk space is low at /: 3.0% free.")


@pytest.fixture
def switch() -> Switch:
    return Switch()


@pytest.fixture
async def administrators(sessions: Sessions, cipher: CredentialCipher) -> dict[str, object]:
    """An active administrator with Telegram and Slack on and Google Chat off; a suspended
    administrator and an ordinary user, each with Telegram on."""
    active = await add_account(sessions, "admin", UserRole.ADMIN)
    suspended = await add_account(sessions, "former", UserRole.ADMIN, UserStatus.SUSPENDED)
    ordinary = await add_account(sessions, "reader")
    turned_off = await add_destination(sessions, cipher, active, Platform.GOOGLE_CHAT)
    async with sessions.begin() as session:
        await session.execute(
            update(NotificationDestination)
            .where(NotificationDestination.id == turned_off)
            .values(enabled=False)
        )
    return {
        "telegram": await add_destination(sessions, cipher, active, Platform.TELEGRAM),
        "slack": await add_destination(sessions, cipher, active, Platform.SLACK),
        "suspended": await add_destination(sessions, cipher, suspended, Platform.TELEGRAM),
        "ordinary": await add_destination(sessions, cipher, ordinary, Platform.TELEGRAM),
    }


async def check(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher | None,
    client: httpx2.AsyncClient,
    switch: Switch,
) -> None:
    await check_alerts(
        sessions, settings, cipher, client, conditions={"disk_free": switch}, disk_usage=no_disk
    )


def texts(platforms: Platforms) -> list[str]:
    return [text for platform in Platform for text in platforms.sent_to(platform)]


async def test_c6_a_condition_found_true_raises_one_alert_sent_once_to_each_active_administrators_destination(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    switch.findings = [DISK_FULL]

    await check(sessions, settings, cipher, platform_http, switch)

    [alert] = await alerts(sessions)
    assert (alert.condition, alert.subject, alert.message) == ("disk_free", "/", DISK_FULL.message)
    assert alert.resolved_at is None and alert.notified_at is not None
    # The administrator's two enabled destinations; not the one turned off,
    # not the suspended administrator's, not the ordinary user's.
    assert sorted(request.url.host for request in platforms.requests) == sorted(
        [HOSTS[Platform.TELEGRAM], HOSTS[Platform.SLACK]]
    )
    assert all(DISK_FULL.message in text for text in texts(platforms))


async def test_c6_without_a_notification_key_the_alert_is_raised_but_sent_to_nobody(
    sessions: Sessions,
    settings: Settings,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    switch.findings = [DISK_FULL]

    await check(sessions, settings, None, platform_http, switch)

    [alert] = await alerts(sessions)
    assert alert.resolved_at is None
    assert platforms.requests == []


async def test_c7_while_the_condition_stays_true_nothing_more_is_sent_until_the_repeat_interval(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    switch.findings = [DISK_FULL]
    for _ in range(3):
        await check(sessions, settings, cipher, platform_http, switch)
    assert len(platforms.requests) == 2

    # The latest check's value replaces the message, without a new notice.
    switch.findings = [Finding("/", "Disk space is low at /: 2.0% free.")]
    await check(sessions, settings, cipher, platform_http, switch)
    assert len(platforms.requests) == 2
    [alert] = await alerts(sessions)
    assert alert.message == "Disk space is low at /: 2.0% free."

    await notified_long_ago(sessions, hours=settings.alert_repeat_hours - 1)
    await check(sessions, settings, cipher, platform_http, switch)
    assert len(platforms.requests) == 2

    await notified_long_ago(sessions, hours=settings.alert_repeat_hours)
    await check(sessions, settings, cipher, platform_http, switch)
    assert len(platforms.requests) == 4
    assert len(await alerts(sessions)) == 1
    latest = [platforms.sent_to(platform)[-1] for platform in (Platform.TELEGRAM, Platform.SLACK)]
    assert all("2.0% free" in text for text in latest)


async def test_c8_a_condition_that_stays_clear_resolves_its_alert_silently_and_a_new_one_is_raised_when_it_returns(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    switch.findings = [DISK_FULL]
    await check(sessions, settings, cipher, platform_http, switch)

    switch.findings = []
    await check(sessions, settings, cipher, platform_http, switch)
    [still_open] = await alerts(sessions)
    assert still_open.resolved_at is None

    await seen_long_ago(sessions, minutes=settings.alert_clear_minutes)
    await check(sessions, settings, cipher, platform_http, switch)
    [resolved] = await alerts(sessions)
    assert resolved.resolved_at is not None
    assert len(platforms.requests) == 2

    switch.findings = [DISK_FULL]
    await check(sessions, settings, cipher, platform_http, switch)

    first, second = await alerts(sessions)
    assert first.id == resolved.id and first.resolved_at == resolved.resolved_at
    assert second.resolved_at is None
    assert len(platforms.requests) == 4


async def test_c8_a_condition_that_wavers_around_its_threshold_keeps_one_alert_and_one_notice(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    for findings in ([DISK_FULL], [], [DISK_FULL], [], [DISK_FULL]):
        switch.findings = findings
        await check(sessions, settings, cipher, platform_http, switch)

    [alert] = await alerts(sessions)
    assert alert.resolved_at is None
    assert len(platforms.requests) == 2


async def test_c8_one_condition_keeps_an_alert_per_subject(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    switch.findings = [Finding("summarise_video", "Summary fails."), Finding("delivery", "Too.")]
    await check(sessions, settings, cipher, platform_http, switch)
    await seen_long_ago(sessions, minutes=settings.alert_clear_minutes)
    switch.findings = [Finding("delivery", "Too.")]
    await check(sessions, settings, cipher, platform_http, switch)

    by_subject = {alert.subject: alert for alert in await alerts(sessions)}
    assert by_subject["summarise_video"].resolved_at is not None
    assert by_subject["delivery"].resolved_at is None
    assert len(platforms.requests) == 4


async def test_c9_a_condition_that_fails_leaves_its_alerts_open_and_the_others_working(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    """A disk path that does not exist, or a later condition with a bug, must not silence every alert."""
    breaks = Switch()
    breaks.findings = [Finding("", "The backup is too old.")]
    conditions = {"disk_free": switch, "backup": breaks}
    await check_alerts(
        sessions, settings, cipher, platform_http, conditions=conditions, disk_usage=no_disk
    )
    await seen_long_ago(sessions, minutes=settings.alert_clear_minutes)

    async def fails(context: CheckContext) -> list[Finding]:
        # A failed query, so that the check's own transaction must survive it.
        await context.session.execute(select(func.no_such_function()))
        return []

    switch.findings = [DISK_FULL]
    await check_alerts(
        sessions,
        settings,
        cipher,
        platform_http,
        conditions={"disk_free": switch, "backup": fails},
        disk_usage=no_disk,
    )

    by_condition = {alert.condition: alert for alert in await alerts(sessions)}
    assert by_condition["backup"].resolved_at is None
    assert by_condition["disk_free"].resolved_at is None
    assert len(platforms.requests) == 4


async def test_c10_a_failing_destination_does_not_stop_the_others_nor_lose_the_alert(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    platforms.answers[HOSTS[Platform.TELEGRAM]] = httpx2.Response(503)
    switch.findings = [DISK_FULL]

    await check(sessions, settings, cipher, platform_http, switch)

    assert len(platforms.sent_to(Platform.TELEGRAM)) == 1
    assert len(platforms.sent_to(Platform.SLACK)) == 1
    [alert] = await alerts(sessions)
    assert alert.resolved_at is None and alert.notified_at is not None


async def test_c10_a_notice_no_destination_took_for_a_passing_reason_is_tried_again_at_the_next_check(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    for platform in (Platform.TELEGRAM, Platform.SLACK):
        platforms.answers[HOSTS[platform]] = httpx2.Response(503)
    switch.findings = [DISK_FULL]

    await check(sessions, settings, cipher, platform_http, switch)
    [alert] = await alerts(sessions)
    assert alert.notified_at is None

    platforms.answers.clear()
    await check(sessions, settings, cipher, platform_http, switch)
    await check(sessions, settings, cipher, platform_http, switch)

    assert len(platforms.requests) == 4
    [alert] = await alerts(sessions)
    assert alert.notified_at is not None


async def test_c10_a_notice_every_destination_refused_waits_for_the_repeat_interval(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    """Trying a refused destination again every minute would not help."""
    for platform in (Platform.TELEGRAM, Platform.SLACK):
        platforms.answers[HOSTS[platform]] = httpx2.Response(403)
    switch.findings = [DISK_FULL]

    await check(sessions, settings, cipher, platform_http, switch)
    await check(sessions, settings, cipher, platform_http, switch)

    assert len(platforms.requests) == 2


async def test_c10_a_notice_whose_sending_broke_is_tried_again_and_the_next_notice_still_sent(
    sessions: Sessions,
    settings: Settings,
    notification_key: SecretStr,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    class BreaksOnce(CredentialCipher):
        broken = False

        def decrypt(self, encrypted: str) -> dict[str, str]:
            if not self.broken:
                self.broken = True
                raise RuntimeError("an unexpected failure while sending")
            return super().decrypt(encrypted)

    switch.findings = [DISK_FULL, Finding("/data", "Disk space is low at /data: 4.0% free.")]
    await check(sessions, settings, BreaksOnce(notification_key), platform_http, switch)

    # Whichever notice came first broke; the other was still sent.
    [broke] = [alert for alert in await alerts(sessions) if alert.notified_at is None]
    assert len(platforms.requests) == 2
    assert not any(broke.message in text for text in texts(platforms))

    await check(sessions, settings, cipher, platform_http, switch)

    assert len(platforms.requests) == 4
    assert len([text for text in texts(platforms) if broke.message in text]) == 2


async def test_c10_a_destination_whose_credentials_cannot_be_read_is_skipped(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    async with sessions.begin() as session:
        await session.execute(
            update(NotificationDestination)
            .where(NotificationDestination.id == administrators["telegram"])
            .values(encrypted_credentials="not encrypted with this key")
        )
    switch.findings = [DISK_FULL]

    await check(sessions, settings, cipher, platform_http, switch)

    assert platforms.sent_to(Platform.TELEGRAM) == []
    assert len(platforms.sent_to(Platform.SLACK)) == 1


async def test_c10_a_message_holds_the_condition_its_value_and_the_admin_page_and_nothing_from_outside(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    administrators: dict[str, object],
) -> None:
    settings = settings.model_copy(
        update={"public_url": HttpUrl("https://nt2w.example.org"), "alert_failures": 2}
    )
    for _ in range(2):
        await add_job(
            sessions, JobStage.SUMMARISE_VIDEO, JobStatus.FAILED, error_class="SummaryFailed"
        )

    await check_alerts(
        sessions,
        settings,
        cipher,
        platform_http,
        conditions={"stage_failures": stage_failures},
        disk_usage=no_disk,
    )

    [text, _] = texts(platforms)
    assert "Summary: 2 jobs failed" in text
    assert "SummaryFailed" in text
    assert "https://nt2w.example.org/admin/jobs" in text
    for request in platforms.requests:
        body = request.content.decode()
        assert ERROR_TEXT_MARKER not in body
        assert "@example.org" not in body
        assert FIELDS[Platform.TELEGRAM]["bot_token"] not in body
        assert "hooks.slack.com/services" not in body


async def test_c10_without_a_public_address_the_message_says_where_to_look(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    switch.findings = [DISK_FULL]

    await check(sessions, settings, cipher, platform_http, switch)

    assert all("Admin, then Jobs" in text for text in texts(platforms))


async def test_a_waiting_account_request_is_sent_with_the_admin_accounts_page_and_never_who_asked(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    administrators: dict[str, object],
) -> None:
    await add_account(sessions, "asker", status=UserStatus.PENDING)

    await check_alerts(
        sessions,
        settings.model_copy(update={"public_url": HttpUrl("https://nt2w.example.org")}),
        cipher,
        platform_http,
        conditions={"accounts_waiting": accounts_waiting},
        disk_usage=no_disk,
    )

    [text, _] = texts(platforms)
    assert "1 account request is waiting for an administrator's approval." in text
    assert text.endswith("See https://nt2w.example.org/admin")
    for request in platforms.requests:
        assert "asker" not in request.content.decode()


async def test_without_a_public_address_a_waiting_account_request_says_to_look_under_admin_accounts(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    administrators: dict[str, object],
) -> None:
    await add_account(sessions, "asker", status=UserStatus.PENDING)

    await check_alerts(
        sessions,
        settings,
        cipher,
        platform_http,
        conditions={"accounts_waiting": accounts_waiting},
        disk_usage=no_disk,
    )

    assert all(text.endswith("See Admin, then Accounts, in NT2W.") for text in texts(platforms))


async def test_c11_a_check_that_finds_another_check_running_does_nothing(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    switch.findings = [DISK_FULL]
    async with sessions.begin() as other_check:
        await other_check.execute(select(func.pg_advisory_xact_lock(HEALTH_CHECK_LOCK_KEY)))

        await check(sessions, settings, cipher, platform_http, switch)

        assert await alerts(sessions) == []
        assert platforms.requests == []

    await check(sessions, settings, cipher, platform_http, switch)
    assert len(await alerts(sessions)) == 1
    assert len(platforms.requests) == 2


async def test_c11_two_checks_at_once_raise_and_send_once(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platform_http: httpx2.AsyncClient,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    switch.findings = [DISK_FULL]

    await asyncio.gather(
        *(check(sessions, settings, cipher, platform_http, switch) for _ in range(4))
    )

    assert len(await alerts(sessions)) == 1
    assert len(platforms.requests) == 2


async def test_c11_a_check_that_stopped_after_claiming_its_notice_does_not_send_it_twice(
    sessions: Sessions,
    settings: Settings,
    cipher: CredentialCipher,
    platforms: Platforms,
    switch: Switch,
    administrators: dict[str, object],
) -> None:
    """The notice is claimed before it is sent: a crash in between loses that message, never repeats it.

    The alert stays open on the Admin jobs page, and is sent again after the repeat interval.
    """

    def stops_before_sending(request: httpx2.Request) -> httpx2.Response:
        raise asyncio.CancelledError

    switch.findings = [DISK_FULL]
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(stops_before_sending)) as dying:
        with pytest.raises(asyncio.CancelledError):
            await check(sessions, settings, cipher, dying, switch)

    async with httpx2.AsyncClient(transport=platforms.transport) as client:
        await check(sessions, settings, cipher, client, switch)
        assert platforms.requests == []

        await notified_long_ago(sessions, hours=settings.alert_repeat_hours)
        await check(sessions, settings, cipher, client, switch)
    assert len(platforms.requests) == 2
