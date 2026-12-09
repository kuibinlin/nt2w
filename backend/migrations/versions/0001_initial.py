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
        # WI-010
        sa.Column("must_change_password", sa.Boolean(), server_default=sa.false(), nullable=False),
        # WI-021
        sa.Column("timezone", sa.String(64), nullable=True),
        sa.Column("lead_in_seconds", sa.Integer(), server_default=sa.text("3"), nullable=False),
        sa.CheckConstraint("lead_in_seconds BETWEEN 0 AND 30", name="lead_in_seconds_range"),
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
    # administration (WI-010)
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "details",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('account_created', 'account_approved', 'account_rejected', "
            "'account_suspended', 'account_reactivated', 'role_changed', "
            "'password_reset', 'password_changed', 'channel_purged')",
            name="audit_action",
        ),
    )

    # channels (WI-009)
    op.create_table(
        "channels",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("youtube_channel_id", sa.String(), nullable=False, unique=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        # WI-029
        sa.Column("last_followed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "youtube_channel_id ~ '^UC[0-9A-Za-z_-]{22}$'", name="youtube_channel_id_format"
        ),
    )
    op.create_table(
        "subscriptions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("channel_id", sa.Uuid(), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("initial_sync_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_successful_discovery_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", "channel_id"),
    )

    # Jobs and their outbox (WI-008, spec §10 and §17.3).
    op.create_table(
        "processing_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("job_key", sa.Text(), nullable=False),
        sa.Column("stage", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("fencing_token", sa.Integer(), nullable=False),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("claimed_at", sa.DateTime(timezone=True)),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("postponed_since", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column("last_error_class", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "stage IN ('noop', 'discovery', 'process_video', 'summarise_video', 'delivery')",
            name="ck_processing_jobs_stage",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'retry_wait', 'succeeded', 'failed')",
            name="ck_processing_jobs_status",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_processing_jobs"),
    )
    # One active job per key. `INSERT … ON CONFLICT` names this condition, and
    # PostgreSQL matches it only when both are written as the same literal SQL.
    op.create_index(
        "uq_processing_jobs_active_job_key",
        "processing_jobs",
        ["job_key"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running', 'retry_wait')"),
    )
    # The Admin jobs page and the metrics (WI-026).
    op.create_index(
        "ix_processing_jobs_active_stage_available_at",
        "processing_jobs",
        ["stage", "available_at"],
        postgresql_where=sa.text("status IN ('queued', 'running', 'retry_wait')"),
    )
    op.create_index("ix_processing_jobs_finished_at", "processing_jobs", ["finished_at"])
    op.create_index(
        "ix_processing_jobs_running_lease_expires_at",
        "processing_jobs",
        ["lease_expires_at"],
        postgresql_where=sa.text("status = 'running'"),
    )

    op.create_table(
        "outbox_events",
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("job_id", name="pk_outbox_events"),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["processing_jobs.id"],
            name="fk_outbox_events_job_id_processing_jobs",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_outbox_events_unpublished_available_at",
        "outbox_events",
        ["available_at"],
        postgresql_where=sa.text("published_at IS NULL"),
    )

    # videos and their transcripts (WI-013), with what discovery learns about them (WI-015)
    op.create_table(
        "videos",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("youtube_video_id", sa.String(), nullable=False, unique=True),
        sa.Column("channel_id", sa.Uuid(), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("title", sa.String(), nullable=True),
        sa.Column("youtube_url", sa.String(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("publication_date", sa.Date(), nullable=False),
        sa.Column("publication_precision", sa.String(16), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("language", sa.String(), nullable=True),
        sa.Column("full_transcript", sa.String(), nullable=True),
        sa.Column(
            "searchable_transcript",
            sa.String(),
            sa.Computed("lower(normalize(full_transcript, NFC))", persisted=True),
            nullable=True,
        ),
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
            "publication_precision IN ('exact', 'date')", name="publication_precision"
        ),
        sa.CheckConstraint(
            "(publication_precision = 'exact') = (published_at IS NOT NULL)",
            name="published_at_only_when_exact",
        ),
        sa.CheckConstraint("duration_seconds >= 0", name="duration_not_negative"),
        sa.CheckConstraint(
            "transcript_status <> 'complete' OR (full_transcript IS NOT NULL "
            "AND asr_model IS NOT NULL AND aligner_model IS NOT NULL)",
            name="complete_transcript_recorded",
        ),
    )
    op.create_index("ix_videos_channel_id", "videos", ["channel_id"])
    # A pipeline job names its video (WI-015); there is one processing job per video, ever (FR-08).
    # No foreign key: see jobs/tables.py.
    op.add_column(
        "processing_jobs",
        sa.Column("video_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        "uq_processing_jobs_process_video_not_failed",
        "processing_jobs",
        ["video_id"],
        unique=True,
        postgresql_where=sa.text("stage = 'process_video' AND status <> 'failed'"),
    )
    # A video's jobs of one stage: the lists read each video's newest
    # `process_video` job (WI-030). Not partial, so that a prepared statement can use it.
    op.create_index("ix_processing_jobs_video_id_stage", "processing_jobs", ["video_id", "stage"])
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
    # summaries (WI-012)
    op.create_table(
        "summaries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "video_id", sa.Uuid(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("language", sa.String(16), nullable=False),
        sa.Column("configuration_key", sa.String(), nullable=False),
        sa.Column("summary_text", sa.String(), nullable=False),
        sa.Column(
            "searchable_text",
            sa.String(),
            sa.Computed("lower(normalize(summary_text, NFC))", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("video_id", "language", "configuration_key"),
        sa.CheckConstraint("language IN ('en', 'zh')", name="language"),
        sa.CheckConstraint("summary_text <> ''", name="summary_text_not_empty"),
    )

    # sync requests (WI-019): one check of a user's channels, holding a run per subscription
    op.create_table(
        "sync_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("trigger_type", sa.String(16), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("from_date", sa.Date(), nullable=True),
        sa.Column("to_date", sa.Date(), nullable=True),
        sa.Column(
            "subscription_id",
            sa.Uuid(),
            sa.ForeignKey("subscriptions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "trigger_type IN ('initial', 'scheduled', 'manual')", name="sync_trigger"
        ),
        sa.CheckConstraint(
            "(from_date IS NULL) = (to_date IS NULL) AND from_date <= to_date",
            name="dates_in_order",
        ),
    )
    op.create_index(
        "ix_sync_requests_user_id_created_at", "sync_requests", ["user_id", "created_at"]
    )

    # sync history (WI-015, WI-019)
    op.create_table(
        "sync_history",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "request_id",
            sa.Uuid(),
            sa.ForeignKey("sync_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("channel_id", sa.Uuid(), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column(
            "subscription_id",
            sa.Uuid(),
            sa.ForeignKey("subscriptions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("processing_jobs.id"), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discovered_count", sa.Integer(), nullable=True),
        sa.Column("last_error", sa.String(), nullable=True),
        sa.Column("window_shortened", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'succeeded', 'failed', 'cancelled')", name="sync_status"
        ),
        sa.CheckConstraint("window_start < window_end", name="window_not_empty"),
    )
    op.create_index("ix_sync_history_subscription_id", "sync_history", ["subscription_id"])
    op.create_index("ix_sync_history_request_id", "sync_history", ["request_id"])
    op.create_index("ix_sync_history_job_id", "sync_history", ["job_id"])

    # schedules (WI-019): one per user, private
    op.create_table(
        "schedules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "check_times",
            postgresql.ARRAY(sa.Time()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("interval_minutes", sa.Integer(), nullable=True),
        sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "(interval_minutes IS NULL) <> (cardinality(check_times) = 0)",
            name="times_or_interval",
        ),
        sa.CheckConstraint("interval_minutes > 0", name="interval_positive"),
    )
    op.create_index(
        "ix_schedules_next_run_at",
        "schedules",
        ["next_run_at"],
        postgresql_where=sa.text("enabled"),
    )

    # notification destinations (WI-016)
    op.create_table(
        "notification_destinations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("encrypted_credentials", sa.String(), nullable=False),
        sa.Column("credential_hint", sa.String(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "platform IN ('telegram', 'google_chat', 'slack')", name="notification_platform"
        ),
    )
    op.create_index(
        "ix_notification_destinations_user_id", "notification_destinations", ["user_id"]
    )

    # notification deliveries (WI-022): one message about a video to one destination
    op.create_table(
        "notification_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "video_id", sa.Uuid(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "destination_id",
            sa.Uuid(),
            sa.ForeignKey("notification_destinations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "summary_id",
            sa.Uuid(),
            sa.ForeignKey("summaries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("processing_jobs.id"), nullable=True, unique=True
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(), nullable=True),
        sa.UniqueConstraint("user_id", "video_id", "destination_id"),
        sa.CheckConstraint("kind IN ('new', 'initial', 'historical')", name="delivery_kind"),
        sa.CheckConstraint(
            "status IN ('pending', 'sending', 'sent', 'failed', 'skipped')",
            name="delivery_status",
        ),
    )
    op.create_index(
        "ix_notification_deliveries_destination_latest",
        "notification_deliveries",
        ["destination_id", "updated_at"],
    )

    # operations (WI-026): the scheduler's heartbeat, and alerts (ADR-0021)
    op.create_table(
        "heartbeats",
        sa.Column("service", sa.Text(), primary_key=True),
        sa.Column("beat_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "alerts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("condition", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column(
            "raised_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("notified_at", sa.DateTime(timezone=True)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "uq_alerts_open_condition_subject",
        "alerts",
        ["condition", "subject"],
        unique=True,
        postgresql_where=sa.text("resolved_at IS NULL"),
    )

    # backups (WI-027): written by the backup service with psql, hence the ID's default
    op.create_table(
        "backup_runs",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        sa.Column("file_name", sa.String(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("failure", sa.String(), nullable=True),
        sa.CheckConstraint(
            "CASE WHEN succeeded"
            " THEN file_name IS NOT NULL AND size_bytes IS NOT NULL AND failure IS NULL"
            " ELSE failure IS NOT NULL END",
            name="outcome",
        ),
    )

    # search (WI-020) compares lower(normalize(text, NFC)) and maps offsets in
    # it back to the text as shown, so lower() must map one character to one
    # and know more than ASCII, as a libc UTF-8 locale's does. A C-locale or
    # ICU database would silently miss matches or fail searches: stop here.
    op.execute(
        """
        DO $$
        BEGIN
          IF lower(normalize('É', NFC)) <> 'é' OR length(lower('İ')) <> 1 THEN
            RAISE EXCEPTION 'NT2W search needs a database whose lower() maps one character '
              'to one beyond ASCII, as a libc UTF-8 locale such as en_US.utf8 does; '
              'this database''s locale does not (spec 17.6, WI-020)';
          END IF;
        END
        $$
        """
    )
    # Trigram indexes on each text as search compares it, declared in
    # search/tables.py. Written as SQL for their operator class.
    # pg_trgm is a trusted extension: the database's owner may create it.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute(
        "CREATE INDEX ix_videos_search_transcript ON videos "
        "USING gin (searchable_transcript gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX ix_videos_search_title ON videos "
        "USING gin (lower(normalize(title, NFC)) gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX ix_summaries_search_summary ON summaries "
        "USING gin (searchable_text gin_trgm_ops)"
    )


def downgrade() -> None:
    op.drop_table("backup_runs")
    op.drop_table("alerts")
    op.drop_table("heartbeats")
    op.drop_table("notification_deliveries")
    op.drop_table("notification_destinations")
    op.drop_table("schedules")
    op.drop_table("sync_history")
    op.drop_table("sync_requests")
    op.drop_table("audit_events")
    op.drop_table("summaries")
    op.drop_table("transcript_segments")
    op.drop_index("ix_processing_jobs_video_id_stage", "processing_jobs")
    op.drop_index("uq_processing_jobs_process_video_not_failed", "processing_jobs")
    op.drop_column("processing_jobs", "video_id")
    op.drop_table("videos")
    op.drop_table("subscriptions")
    op.drop_table("channels")
    op.drop_table("outbox_events")
    op.drop_table("processing_jobs")
    op.drop_table("sessions")
    op.drop_table("users")
    op.execute("DROP EXTENSION IF EXISTS pg_trgm")
