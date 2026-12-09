"""The health check: raise, send and resolve alerts (spec §17.8, ADR-0021).

The scheduler runs `check_alerts` every `NT2W_ALERT_CHECK_SECONDS`. One
check is two steps:

1. In one transaction, under an advisory lock so that two schedulers do not
   both check: evaluate every condition of `conditions.CONDITIONS`; raise an
   alert for each new finding, update the message of each alert still found,
   and resolve each open alert no longer found. Then claim the notices that
   are due, by setting `notified_at`: an alert never sent, or last sent longer
   ago than `NT2W_ALERT_REPEAT_HOURS`. Commit.
2. With no transaction open, send each claimed notice to every enabled
   destination of every active administrator.

A notice is claimed before it is sent, so it is sent at most once per claim:
a scheduler that stops between the two steps loses that message, which the
repeat interval sends again, and the alert is on the Admin jobs page all the
while. Marking it after sending would need the lock held across the sends, a
transaction open around HTTP calls, or else two schedulers could both send it.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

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

# The advisory lock only one health check holds at a time: "NTW" and "ALT" in
# ASCII, apart from the scheduler tick's own.
HEALTH_CHECK_LOCK_KEY = 0x4E5457_414C54

ADMIN_JOBS_PATH = "/admin/jobs"


@dataclass(frozen=True)
class _Notice:
    condition: str
    subject: str
    message: str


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
        await _raise_and_resolve(session, CheckContext(session, settings, disk_usage), conditions)
        notices = await _claim_due_notices(session, settings)

    for notice in notices:
        if cipher is None:
            logger.warning(
                "alert not sent: NT2W_NOTIFICATION_KEY is not set",
                condition=notice.condition,
                subject=notice.subject,
            )
            continue
        sent = await notify_administrators(
            sessions, cipher, client, _message_text(notice, settings)
        )
        logger.info(
            "alert sent", condition=notice.condition, subject=notice.subject, destinations=sent
        )


async def _raise_and_resolve(
    session: AsyncSession, context: CheckContext, conditions: Mapping[str, Condition]
) -> None:
    """Bring the open alerts in line with what the conditions find now."""
    found: dict[tuple[str, str], str] = {}
    for name, condition in conditions.items():
        for finding in await condition(context):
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
            alert.last_seen_at = func.now()
    for (name, subject), alert in open_alerts.items():
        if (name, subject) not in found:
            alert.resolved_at = func.now()
            logger.info("alert resolved", condition=name, subject=subject)
    await session.flush()


async def _claim_due_notices(session: AsyncSession, settings: Settings) -> list[_Notice]:
    """Mark as notified now the open alerts never sent or not sent within the repeat interval."""
    repeat_after = func.now() - timedelta(hours=settings.alert_repeat_hours)
    claimed = await session.execute(
        update(Alert)
        .where(
            Alert.resolved_at.is_(None),
            or_(Alert.notified_at.is_(None), Alert.notified_at <= repeat_after),
        )
        .values(notified_at=func.now())
        .returning(Alert.condition, Alert.subject, Alert.message, Alert.raised_at)
        .execution_options(synchronize_session=False)
    )
    rows = sorted(claimed.all(), key=lambda row: row.raised_at)
    return [_Notice(row.condition, row.subject, row.message) for row in rows]


def _message_text(notice: _Notice, settings: Settings) -> str:
    """The alert as administrators read it: what was found, and where to look."""
    if settings.public_url is None:
        where = "See Admin, then Jobs, in NT2W."
    else:
        where = f"See {str(settings.public_url).rstrip('/')}{ADMIN_JOBS_PATH}"
    return f"NT2W alert\n{notice.message}\n{where}"
