"""The backup_runs table: one row for each backup the backup service tried (WI-027).

The rows are written by `backup/backup.sh` with psql, not by this package, which
is why the ID has a server default. No secret is recorded: a failure has a short
reason, and the details are in the backup service's log.
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, text
from sqlalchemy.orm import Mapped, mapped_column

from nt2w.core.database import Base


class BackupRun(Base):
    __tablename__ = "backup_runs"
    __table_args__ = (
        CheckConstraint(
            "CASE WHEN succeeded"
            " THEN file_name IS NOT NULL AND size_bytes IS NOT NULL AND failure IS NULL"
            " ELSE failure IS NOT NULL END",
            name="outcome",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    succeeded: Mapped[bool]
    file_name: Mapped[str | None]
    """The dump's name in the backup folder, such as nt2w-20261209T030000Z.dump."""
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    failure: Mapped[str | None]
    """Why the backup failed, in a few words; the service's log has pg_dump's own message."""
