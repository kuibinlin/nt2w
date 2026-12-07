"""Baseline: an empty schema that later revisions build on.

It gives the migrate job and the migration tests a real revision to run before
the first table exists.

Revision ID: 7a9d338a1f1a
Revises:
Create Date: 2026-12-07 23:30:14.979163
"""

from collections.abc import Sequence

revision: str = "7a9d338a1f1a"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
