"""Heartbeats: each background service writes when it last did its work, for the Admin jobs page, the metrics and alerts.

The scheduler writes its row in the transaction of each tick it runs, so a
beat means a tick that committed. PostgreSQL's clock is used, as for jobs, so
that every process reading the row agrees on its age.
"""

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from nt2w.operations.tables import Heartbeat

SCHEDULER = "scheduler"


async def record_heartbeat(session: AsyncSession, service: str) -> None:
    """Write that `service` is alive now, in the caller's transaction."""
    await session.execute(
        insert(Heartbeat)
        .values(service=service, beat_at=func.now())
        .on_conflict_do_update(index_elements=[Heartbeat.service], set_={"beat_at": func.now()})
    )
