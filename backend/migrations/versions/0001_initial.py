"""The whole schema, in one revision, until the first deployment whose data is kept.

Until then this revision is edited in place as tables are added, and databases
are rebuilt with `make db-reset` instead of migrated (ADR-0004).
tests/integration/test_migrations.py fails if it and the tables declared in
the code differ.

Revision ID: 0001
Revises:
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # accounts (WI-006)
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False, unique=True),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("username = lower(username)", name="username_lower_case"),
        sa.CheckConstraint("role IN ('admin', 'user')", name="user_role"),
        sa.CheckConstraint(
            "status IN ('pending', 'active', 'rejected', 'suspended')", name="user_status"
        ),
    )
    op.create_index("uq_users_email_lower_case", "users", [sa.text("lower(email)")], unique=True)
    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])

    # videos and their transcripts (WI-013); discovery adds the rest of the videos columns
    op.create_table(
        "videos",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("youtube_video_id", sa.String(), nullable=False, unique=True),
        sa.Column("language", sa.String(), nullable=True),
        sa.Column("full_transcript", sa.String(), nullable=True),
        sa.Column("transcript_status", sa.String(16), nullable=False),
        sa.Column("transcript_truncated", sa.Boolean(), nullable=False),
        sa.Column("asr_model", sa.String(), nullable=True),
        sa.Column("aligner_model", sa.String(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "transcript_status IN ('pending', 'complete')", name="transcript_status"
        ),
        sa.CheckConstraint(
            "transcript_status <> 'complete' OR (full_transcript IS NOT NULL "
            "AND asr_model IS NOT NULL AND aligner_model IS NOT NULL)",
            name="complete_transcript_recorded",
        ),
    )
    op.create_table(
        "transcript_segments",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "video_id", sa.Uuid(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("segment_index", sa.Integer(), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("tokens", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint("video_id", "segment_index"),
        sa.CheckConstraint("segment_index >= 0", name="index_not_negative"),
        sa.CheckConstraint("start_ms >= 0", name="start_not_negative"),
        sa.CheckConstraint("end_ms >= start_ms", name="end_not_before_start"),
        sa.CheckConstraint("jsonb_typeof(tokens) = 'array'", name="tokens_a_list"),
    )


def downgrade() -> None:
    op.drop_table("transcript_segments")
    op.drop_table("videos")
    op.drop_table("sessions")
    op.drop_table("users")
