"""The health check: raise, send and resolve alerts (spec §17.8, ADR-0021).

The scheduler runs `check_alerts` every `NT2W_ALERT_CHECK_SECONDS`. One
check is two steps:

1. In one transaction, under an advisory lock so that two schedulers do not
   both check: evaluate every condition of `conditions.CONDITIONS`; raise an
   alert for each new finding, update the message of each alert still found,
   and resolve each open alert not found for `NT2W_ALERT_CLEAR_MINUTES`. Then
   claim the notices that are due, by setting `notified_at`: an alert never
   sent, or last sent longer ago than `NT2W_ALERT_REPEAT_HOURS`. Commit.
2. With no transaction open, send each claimed notice to every enabled
   destination of every active administrator.

A notice is claimed before it is sent, so it is sent at most once per claim:
a scheduler that stops between the two steps loses that message, which the
repeat interval sends again, and the alert is on the Admin jobs page all the
while. Marking it after sending would mean either holding the lock, and so a
transaction, open across the HTTP calls, or letting two schedulers both send it.
A notice that no destination took, while one failed for a reason that may
pass, is given back, so that the next check tries again.

An alert closes only after its condition has stayed clear for a while, so
that a value wavering around its threshold keeps one alert, and one notice,
rather than raising a new one each time it returns. A condition that fails
to evaluate is logged, and its open alerts stay as they are.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

import httpx2
import structlog
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nt2w.core.settings import Settings
from nt2w.notifications.administrators import notify_administrators
from nt2w.notifications.credentials import CredentialCipher
from nt2w.operations.conditions import (
    CONDITIONS,
    CheckContext,
    Condition,
    DiskUsage,
    read_disk_usage,
)
from nt2w.operations.tables import Alert

logger = structlog.stdlib.get_logger(__name__)

# The advisory lock that lets only one health check run at a time: "NTW" and
# "ALT" in ASCII, distinct from the scheduler tick's lock.
HEALTH_CHECK_LOCK_KEY = 0x4E5457_414C54

ADMIN_JOBS_PATH = "/admin/jobs"
# Where administrators act on an alert, by condition: (path, the Admin page's
# name); every other alert is read on the Admin jobs page.
ADMIN_PAGES = {"accounts_waiting": ("/admin", "Accounts")}


@dataclass(frozen=True)
class _Notice:
    alert_id: UUID
    condition: str
    subject: str
    message: str
    claimed_at: datetime
    previously_notified_at: datetime | None


async def check_alerts(
    sessions: async_sessionmaker[AsyncSession],
    settings: Settings,
    cipher: CredentialCipher | None,
    client: httpx2.AsyncClient,
    *,
    conditions: Mapping[str, Condition] = CONDITIONS,
    disk_usage: Callable[[Path], DiskUsage] = read_disk_usage,
) -> None:
    """Evaluate the conditions, raise and resolve alerts, and send the notices that are due.

    Without a notification key (`cipher` None) alerts are raised and shown,
    and their notices are logged as not sent.
    """
    async with sessions.begin() as session:
        holds_lock = await session.scalar(
            select(func.pg_try_advisory_xact_lock(HEALTH_CHECK_LOCK_KEY))
        )
        if not holds_lock:
            return
        now = await session.scalar(select(func.now()))
        assert now is not None  # now() is never NULL
        context = CheckContext(session, settings, disk_usage)
        await _raise_and_resolve(session, context, conditions, now)
        notices = await _claim_due_notices(session, settings, now)

    for notice in notices:
        log = logger.bind(condition=notice.condition, subject=notice.subject)
        if cipher is None:
            log.warning("alert not sent: NT2W_NOTIFICATION_KEY is not set")
            continue
        try:
            reach = await notify_administrators(
                sessions, cipher, client, _message_text(notice, settings)
            )
        except Exception:  # the isolation point: one notice must not keep back the others
            log.exception("alert not sent")
            await _give_back(sessions, notice)
            continue
        log.info("alert sent", destinations=reach.sent)
        if reach.sent == 0 and reach.failed_for_now > 0:
            await _give_back(sessions, notice)


async def _raise_and_resolve(
    session: AsyncSession,
    context: CheckContext,
    conditions: Mapping[str, Condition],
    now: datetime,
) -> None:
    """Bring the open alerts in line with what the conditions find now."""
    found: dict[tuple[str, str], str] = {}
    failed: set[str] = set()
    for name, condition in conditions.items():
        try:
            # A savepoint, so that a failed query leaves the check's transaction usable.
            async with session.begin_nested():
                findings = await condition(context)
        except Exception:  # the isolation point: one broken condition must not silence the rest
            logger.exception("alert condition failed", condition=name)
            failed.add(name)
            continue
        for finding in findings:
            found[(name, finding.subject)] = finding.message

    open_alerts = {
        (alert.condition, alert.subject): alert
        for alert in await session.scalars(select(Alert).where(Alert.resolved_at.is_(None)))
    }
    for (name, subject), message in found.items():
        alert = open_alerts.get((name, subject))
        if alert is None:
            session.add(Alert(condition=name, subject=subject, message=message))
            logger.warning("alert raised", condition=name, subject=subject)
        else:
            alert.message = message
            alert.last_seen_at = now
    clear_since = now - timedelta(minutes=context.settings.alert_clear_minutes)
    for (name, subject), alert in open_alerts.items():
        stays_open = (name, subject) in found or name in failed or alert.last_seen_at > clear_since
        if not stays_open:
            alert.resolved_at = now
            logger.info("alert resolved", condition=name, subject=subject)
    await session.flush()


async def _claim_due_notices(
    session: AsyncSession, settings: Settings, now: datetime
) -> list[_Notice]:
    """Mark as notified now the open alerts never sent or not sent within the repeat interval."""
    repeat_after = now - timedelta(hours=settings.alert_repeat_hours)
    due = await session.scalars(
        select(Alert)
        .where(
            Alert.resolved_at.is_(None),
            or_(Alert.notified_at.is_(None), Alert.notified_at <= repeat_after),
        )
        .order_by(Alert.raised_at)
        .execution_options(populate_existing=True)
    )
    notices = []
    for alert in due:
        notices.append(
            _Notice(alert.id, alert.condition, alert.subject, alert.message, now, alert.notified_at)
        )
        alert.notified_at = now
    return notices


async def _give_back(sessions: async_sessionmaker[AsyncSession], notice: _Notice) -> None:
    """Make the notice due again, unless another check has claimed it since."""
    async with sessions.begin() as session:
        await session.execute(
            update(Alert)
            .where(Alert.id == notice.alert_id, Alert.notified_at == notice.claimed_at)
            .values(notified_at=notice.previously_notified_at)
        )


def _message_text(notice: _Notice, settings: Settings) -> str:
    """The alert as administrators read it: what was found, and where to look."""
    path, page = ADMIN_PAGES.get(notice.condition, (ADMIN_JOBS_PATH, "Jobs"))
    if settings.public_url is None:
        where = f"See Admin, then {page}, in NT2W."
    else:
        where = f"See {str(settings.public_url).rstrip('/')}{path}"
    return f"NT2W alert\n{notice.message}\n{where}"
