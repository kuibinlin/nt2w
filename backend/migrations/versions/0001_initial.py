"""The whole schema, in one revision, until the first deployment whose data is kept.

Until then this revision is edited in place as tables are added, and databases
are rebuilt with `make db-reset` instead of migrated (ADR-0004). It is empty
until the first table exists.

Revision ID: 0001
Revises:
Create Date: 2026-12-07
"""

from collections.abc import Sequence

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
