"""The backend's settings, read once from the environment and checked at start-up.

Every setting is an environment variable named NT2W_<FIELD>, listed in
.env.example. Nothing else in the backend reads the environment:
code is given a Settings object.
"""

import base64
import tempfile
from datetime import time
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import (
    Field,
    HttpUrl,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ENVIRONMENT_PREFIX = "NT2W_"

# The async psycopg 3 driver (spec section 17.1). Alembic uses the same
# address with a synchronous engine, which this driver also supports.
DATABASE_DRIVER = "postgresql+psycopg"

# The API container may use 512 MiB (compose.yaml); password hashes running at
# once may take this much of it.
PASSWORD_HASH_MEMORY_BUDGET_KIB = 384 * 1024

# The most check times a day one schedule may list.
MAX_CHECK_TIMES = 24

# The public address goes into every notification; a longer one is a mistake.
MAX_PUBLIC_URL_LENGTH = 200

# A token shorter than this could be guessed; `openssl rand -hex 32` gives 64.
MIN_METRICS_TOKEN_LENGTH = 32

# A model revision is pinned to a git commit on Hugging Face, never a branch or tag.
COMMIT_ID_PATTERN = r"^[0-9a-f]{40}$"

# The models NT2W was tested with, used unless the operator sets others (ADR-0028).
# The 1.7B speech model has no tested commit, so the operator must give one.
TESTED_MODEL_REVISIONS = {"Qwen/Qwen3-ASR-0.6B": "7f1569a48a89f3e3f4dc3a5c9d28bddd903bc76c"}
TESTED_ALIGNER_REVISION = "c07281df297b9905d24a508279258cccf987a064"
DEFAULT_SUMMARY_MODEL = "qwen3:4b-instruct"  # ADR-0027


class SettingsError(Exception):
    """The environment is missing a setting or holds an invalid one."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix=ENVIRONMENT_PREFIX)

    database_url: SecretStr
    """For example postgresql+psycopg://user:password@host:5432/name."""

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    log_format: Literal["json", "console"] = "json"
    """json for the running stack; console for reading by eye during development."""

    # Argon2id cost (spec section 17.2). The floor is OWASP's minimum; the
    # defaults are RFC 9106's second recommendation. Higher is slower to sign in.
    password_hash_time_cost: int = Field(default=3, ge=2, le=10)
    password_hash_memory_kib: int = Field(
        default=65_536, ge=19_456, le=PASSWORD_HASH_MEMORY_BUDGET_KIB
    )
    password_hash_parallelism: int = Field(default=4, ge=1, le=16)
    password_hash_concurrency: int = Field(default=2, ge=1, le=16)
    """Hashes computed at once; each holds password_hash_memory_kib while it runs."""

    session_lifetime_days: int = Field(default=14, ge=1, le=90)

    session_cookie_secure: bool = True
    """Send the session cookie over HTTPS only. Off only for plain HTTP on this machine."""

    login_failure_limit: int = Field(default=5, ge=1, le=100)
    """Failed sign-ins allowed for one username within the window before it is refused."""

    login_failure_window_minutes: int = Field(default=15, ge=1, le=1440)

    self_registration: bool = False
    """Let people ask for an account, which waits for an administrator's approval (FR-01)."""

    registration_limit: int = Field(default=10, ge=1, le=1000)
    """Requests for an account accepted within the window, from everyone together."""

    registration_window_minutes: int = Field(default=60, ge=1, le=1440)

    channel_lookup_timeout_seconds: int = Field(default=15, ge=1, le=120)
    """How long to wait on YouTube for each step of finding a channel from its handle."""

    # The summary model (FR-11, ADR-0006): a local Ollama through its
    # OpenAI-compatible API.
    summary_base_url: HttpUrl = HttpUrl("http://ollama:11434/v1")
    summary_model: str | None = Field(default=DEFAULT_SUMMARY_MODEL, min_length=1)
    """The model's name on the server, quantisation included (an Ollama tag); None, summaries are switched off."""

    summary_context_tokens: int = Field(default=8192, ge=8192, le=1_048_576)
    """The context the server gives the model; prompts are sized to fit it.

    Below 8192, notes on a long transcript might not fit two to a prompt to be combined.
    """

    summary_timeout_seconds: int = Field(default=600, ge=10, le=7200)
    """How long one reply from the model may take."""

    default_timezone: ZoneInfo = ZoneInfo("Asia/Singapore")
    """The time zone of every user who has not chosen their own on the Settings page (spec §2).

    An IANA name. Their first syncs, check times and dates are in it (FR-04, FR-05).
    """

    # Scheduled and manual synchronisation (FR-05, FR-06, spec §17.4).
    schedule_default_times: list[time] = [time(8), time(12), time(20)]
    """Everyone's check times until they choose their own, in their time zone; a JSON list such as ["08:00","20:00"]."""

    schedule_min_interval_minutes: int = Field(default=5, ge=1, le=1440)
    """The shortest interval a user may choose between automatic checks."""

    scheduler_tick_seconds: int = Field(default=60, ge=5, le=3600)
    """How often the scheduler looks for due schedules."""

    sync_max_days: int = Field(default=31, ge=3, le=366)
    """The most local dates a manual range covers, and the most days (of 24 hours) a scheduled check catches up after downtime.

    At least 3, the dates a scheduled check always looks back.
    """

    manual_syncs_per_hour: int = Field(default=10, ge=1, le=1000)
    """Checks one user may ask for by hand in an hour."""

    # Quotas and per-client request limits (ADR-0020).
    channels_per_user: int = Field(default=200, ge=1, le=10_000)
    """The most channels one user may follow, paused ones included; four times the most the specification expects (§17.9)."""

    follows_per_hour: int = Field(default=20, ge=1, le=1000)
    """Channels one user may start to follow in an hour, each of which starts a sync that asks YouTube about it."""

    redis_url: SecretStr | None = None
    """Where the job processes carry job messages and the API counts requests per client, such as redis://:password@redis:6379/0.

    Required by the API (`main.create_app_from_environment`) and the job
    processes. An application built without it, as tests not about the limits
    build theirs, applies no per-client limit.
    """

    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)
    """How many reverse proxies in front of NT2W append the client's address to X-Forwarded-For (core/client_address.py).

    0, the default, trusts no header. Every request then comes from the
    frontend and clients cannot be told apart, so the per-client limits on
    sign-in and registration are off. Behind one reverse proxy (Caddy, nginx,
    Traefik) set 1.
    """

    sign_in_client_limit: int = Field(default=30, ge=1, le=10_000)
    """Sign-in attempts one client may make within the window, whatever the usernames (§17.2)."""

    sign_in_client_window_minutes: int = Field(default=15, ge=1, le=1440)

    registration_client_limit: int = Field(default=5, ge=1, le=1000)
    """Requests for an account one client may send within the window."""

    registration_client_window_minutes: int = Field(default=60, ge=1, le=1440)

    search_account_limit: int = Field(default=60, ge=1, le=10_000)
    """Searches, pages of results included, one signed-in account may run within the window."""

    search_account_window_minutes: int = Field(default=1, ge=1, le=1440)

    # Notification destinations (FR-15, spec §17.7).
    notification_key: SecretStr | None = None
    """Encrypts destinations' tokens and webhook URLs in the database. Without it none can be saved or used.

    32 random bytes in URL-safe base64 (a Fernet key). Kept apart from the
    database and backed up with it: destinations saved under a key cannot be
    read without that key.
    """

    notification_timeout_seconds: int = Field(default=10, ge=1, le=60)
    """How long a chat platform may take to answer one message."""

    notification_tests_per_hour: int = Field(default=10, ge=1, le=100)
    """Test messages one user may send in an hour, across all their destinations."""

    # Search (FR-12, spec §17.6).
    search_timeout_ms: int = Field(default=5000, ge=100, le=60_000)
    """How long each database statement of a search may run before the search is stopped and the user is asked to narrow it.

    A search runs up to three statements (the videos, their segments, their
    summaries), so it can take up to three times this in all.

    The bound on searches too short for the trigram indexes (spec §17.6).
    """

    public_url: HttpUrl | None = None
    """The address at which users reach this NT2W, such as https://nt2w.example.org.

    When it is set, each notification links to the video's page here as well as
    to YouTube (AC-32), and each alert to the Admin jobs page; without it, the
    notification links to YouTube only.
    """

    # Operations (spec §17.8, ADR-0021).
    metrics_token: SecretStr | None = None
    """Lets a Prometheus read GET /metrics with `Authorization: Bearer <token>`. Unset, only administrators' sessions may.

    At least 32 characters, such as `openssl rand -hex 32`.
    """

    # The health check the scheduler runs, and the thresholds of its conditions.
    alert_check_seconds: int = Field(default=60, ge=10, le=3600)
    """How often the scheduler checks the conditions that raise alerts."""

    alert_repeat_hours: int = Field(default=24, ge=1, le=30 * 24)
    """An alert still open this long after administrators were last told is sent to them again."""

    alert_clear_minutes: int = Field(default=15, ge=1, le=24 * 60)
    """An open alert closes once its condition has not been found for this long."""

    alert_disk_path: Path = Path("/")
    """The path whose disk is watched, as the scheduler's container sees it."""

    alert_disk_free_percent: int = Field(default=10, ge=1, le=90)
    """Alert when less than this share of that disk is free."""

    alert_scheduler_stale_minutes: int = Field(default=10, ge=2, le=24 * 60)
    """Alert when the scheduler has not finished a tick for this long."""

    alert_queue_wait_minutes: int = Field(default=240, ge=5, le=7 * 24 * 60)
    """Alert when a stage's oldest job has been due this long, and none of its jobs started meanwhile."""

    alert_backup_max_age_hours: int = Field(default=26, ge=2, le=30 * 24)
    """Alert when no backup has worked for this long; above the backup service's own interval."""

    alert_failures: int = Field(default=5, ge=1, le=1000)
    """Alert when this many jobs of one stage failed within the window (for good, or waiting to retry)."""

    alert_failure_window_minutes: int = Field(default=60, ge=5, le=24 * 60)

    @field_validator("public_url", "metrics_token", mode="before")
    @classmethod
    def _empty_means_not_set(cls, value: object) -> object:
        # Compose passes an unset variable as an empty string.
        return None if value == "" else value

    @field_validator("summary_model", mode="before")
    @classmethod
    def _empty_switches_summaries_off(cls, value: object) -> object:
        # Unset, the model is the default; set empty, there is none (ADR-0028).
        return None if value == "" else value

    @field_validator("public_url")
    @classmethod
    def _must_be_a_plain_address(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value is None:
            return value
        if value.username or value.password or value.query or value.fragment:
            raise ValueError("must be an address without a user, query or fragment")
        if len(str(value)) > MAX_PUBLIC_URL_LENGTH:
            raise ValueError(f"must be at most {MAX_PUBLIC_URL_LENGTH} characters")
        return value

    @field_validator("metrics_token")
    @classmethod
    def _long_enough_to_guess_never(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < MIN_METRICS_TOKEN_LENGTH:
            raise ValueError(f"must be at least {MIN_METRICS_TOKEN_LENGTH} characters")
        return value

    @field_validator("notification_key")
    @classmethod
    def _must_be_a_fernet_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return value
        try:
            key = base64.urlsafe_b64decode(value.get_secret_value().encode("ascii"))
        except ValueError:
            # Neither chained nor quoted: the rejected value is the key itself.
            raise ValueError("is not a key: 32 random bytes in URL-safe base64") from None
        if len(key) != 32:
            raise ValueError("is not a key: 32 random bytes in URL-safe base64")
        return value

    @field_validator("redis_url")
    @classmethod
    def _must_be_a_redis_address(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return value
        scheme = value.get_secret_value().partition("://")[0]
        if scheme not in ("redis", "rediss"):
            raise ValueError("must start with redis:// or rediss://")
        return value

    @field_validator("schedule_default_times")
    @classmethod
    def _one_to_24_distinct_times(cls, value: list[time]) -> list[time]:
        has_repeats = len(set(value)) != len(value)
        if has_repeats or not 1 <= len(value) <= MAX_CHECK_TIMES:
            raise ValueError(f"must list 1 to {MAX_CHECK_TIMES} different times")
        if any(
            check_time.second or check_time.microsecond or check_time.tzinfo for check_time in value
        ):
            raise ValueError("must be local times in whole minutes, such as 08:00")
        return sorted(value)

    @field_validator("database_url")
    @classmethod
    def _must_be_a_psycopg_postgres_address(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
        except ArgumentError, ValueError:
            # SQLAlchemy's own message can quote part of the address, password included.
            raise ValueError("is not a database address") from None
        if url.drivername != DATABASE_DRIVER:
            raise ValueError(f"must start with {DATABASE_DRIVER}://")
        return value

    @model_validator(mode="after")
    def _stale_means_ticks_were_missed(self) -> Settings:
        if self.alert_scheduler_stale_minutes * 60 < 2 * self.scheduler_tick_seconds:
            raise ValueError(
                f"{ENVIRONMENT_PREFIX}ALERT_SCHEDULER_STALE_MINUTES must be at least two "
                f"{ENVIRONMENT_PREFIX}SCHEDULER_TICK_SECONDS intervals"
            )
        return self

    @model_validator(mode="after")
    def _password_hashing_must_fit_in_memory(self) -> Settings:
        if self.password_hash_memory_kib * self.password_hash_concurrency > (
            PASSWORD_HASH_MEMORY_BUDGET_KIB
        ):
            raise ValueError(
                f"{ENVIRONMENT_PREFIX}PASSWORD_HASH_MEMORY_KIB times "
                f"{ENVIRONMENT_PREFIX}PASSWORD_HASH_CONCURRENCY must not exceed "
                f"{PASSWORD_HASH_MEMORY_BUDGET_KIB} KiB"
            )
        return self


class JobSettings(Settings):
    """Settings of the processes that run jobs: the dispatcher and the workers.

    The API writes jobs to PostgreSQL only, so it needs none of these. The
    defaults and their reasons are in ADR-0005 (OD-11). The API's settings are
    inherited too; those for sign-in go unused here.
    """

    redis_url: SecretStr
    """As for the API, but required: Redis carries the job messages."""

    job_lease_seconds: int = Field(default=120, ge=30, le=3600)
    """How long a claimed job stays its worker's without a heartbeat."""

    job_heartbeat_seconds: float = Field(default=10, ge=1, le=600)
    """How often a running job's lease is extended."""

    job_max_attempts: int = Field(default=5, ge=1, le=20)
    """Attempts before a job fails for good; a lease that expires counts as one."""

    job_retry_base_seconds: int = Field(default=60, ge=1, le=3600)
    """Delay before the second attempt; each later delay doubles, with jitter."""

    job_retry_max_seconds: int = Field(default=3600, ge=1, le=86400)
    """The longest delay between two attempts."""

    job_redelivery_seconds: int = Field(default=900, ge=60, le=86400)
    """How long a job's message may go unanswered before it is sent again."""

    job_stream_max_messages: int = Field(default=100_000, ge=1000, le=10_000_000)
    """About how many messages one stage's stream keeps; the oldest beyond it are dropped (ADR-0013).

    A stage with no worker running, such as transcription without its Compose
    profile, has its messages sent again at every redelivery interval; this
    keeps Redis from filling. A dropped message is sent again like a lost one.
    """

    # Postponement (ADR-0013): a job that cannot run yet, such as a live stream, waits.
    job_postpone_minutes: int = Field(default=60, ge=1, le=24 * 60)
    """How long a postponed job waits before it is tried again (between half of it and all of it)."""

    job_postpone_max_hours: int = Field(default=7 * 24, ge=1, le=90 * 24)
    """A job still postponed this long after it was queued fails for good instead."""

    # How many jobs of a stage one worker process runs at once (spec §17.3, ADR-0013).
    transcription_concurrent_jobs: int = Field(default=1, ge=1, le=4)
    """process_video jobs per transcription worker; the models serve one at a time (ADR-0008)."""

    summary_concurrent_jobs: int = Field(default=1, ge=1, le=16)
    """summarise_video jobs per worker; keep within what the summary model's server runs in parallel."""

    # The download stage (spec sections 17.3 and 19.8).
    download_folder: Path = Path(tempfile.gettempdir()) / "nt2w-jobs"
    """Each job's working folder is made here and removed when the job ends."""

    download_max_duration_minutes: int = Field(default=120, ge=1, le=24 * 60)
    """Longer videos, and videos whose length YouTube does not give, are not downloaded."""

    download_socket_timeout_seconds: int = Field(default=30, ge=1, le=300)
    """How long YouTube may stay silent before a download fails and is retried."""

    download_timeout_minutes: int = Field(default=30, ge=1, le=24 * 60)
    """How long one download may take in all before it fails and is retried."""

    download_conversion_timeout_seconds: int = Field(default=600, ge=10, le=2 * 60 * 60)
    """How long FFmpeg may take to convert one video's audio."""

    download_abandoned_folder_hours: int = Field(default=24, ge=1, le=30 * 24)
    """A job folder older than this was left by a worker that was killed; the sweep removes it."""

    # Discovery (FR-06, OD-09).
    discovery_include_shorts: bool = False
    """Discover YouTube Shorts too. Off by default (OD-09)."""

    discovery_timeout_seconds: int = Field(default=30, ge=1, le=300)
    """How long YouTube may stay silent while a channel's feed or pages are read."""

    discovery_history_max_videos: int = Field(default=200, ge=10, le=5000)
    """The most videos read from one channel tab in one run; a run needing more fails, visibly."""

    discovery_history_concurrent_walks: int = Field(default=2, ge=1, le=10)
    """Channels one worker lists through yt-dlp at once; each walk needs about 45 MiB of its memory."""

    # The transcription stage (FR-09; ADR-0001, ADR-0008).
    transcription_model: Literal["Qwen/Qwen3-ASR-0.6B", "Qwen/Qwen3-ASR-1.7B"] = (
        "Qwen/Qwen3-ASR-0.6B"
    )
    """Qwen3-ASR's size: 0.6B until the benchmark on the deployment host (ADR-0008, OD-03)."""

    transcription_model_revision: str | None = Field(default=None, pattern=COMMIT_ID_PATTERN)
    """The commit of the model's `-hf` checkpoint (spec §18.4); unset, the tested one, if the model has one."""

    transcription_aligner_revision: str = Field(
        default=TESTED_ALIGNER_REVISION, pattern=COMMIT_ID_PATTERN
    )
    """The commit of Qwen3-ForcedAligner-0.6B's `-hf` checkpoint."""

    transcription_device: Literal["auto", "cpu", "cuda", "mps"] = "auto"
    """Where the models run; auto takes a CUDA GPU when PyTorch can use one, else a Mac's GPU (mps, for a worker running natively there), else the CPU."""

    transcription_chunk_seconds: int = Field(default=60, ge=10, le=180)
    """The longest piece of audio sent to the models at once (spec §19.3); the aligner takes at most 180."""

    transcription_max_segment_seconds: int = Field(default=30, ge=5, le=300)
    """A transcript segment longer than this is cut between words (spec §19.7, OD-17)."""

    transcription_decode_timeout_seconds: int = Field(default=600, ge=10, le=2 * 60 * 60)
    """How long FFmpeg may take to decode one video's audio for the models."""

    # Notifications (FR-16, spec §17.7). The worker sends them, with the
    # notification key and timeout of the settings above.
    notify_initial_sync: bool = True
    """Notify about videos found by a channel's first sync, published in the three dates before it was followed (ADR-0018)."""

    notify_historical: bool = False
    """Notify about older videos, found by a check of past dates (ADR-0018). Off, so that a backfill does not flood anyone."""

    @model_validator(mode="after")
    def _tested_model_revision_by_default(self) -> JobSettings:
        if self.transcription_model_revision is None:
            self.transcription_model_revision = TESTED_MODEL_REVISIONS.get(self.transcription_model)
        return self

    @model_validator(mode="after")
    def _abandoned_folders_must_outlast_a_job(self) -> JobSettings:
        # A running job last changes its folder when its audio is written, then
        # transcribes for a while: about 0.6 minutes per minute of audio on a
        # CPU (spec section 19.10). Four times the longest video leaves room
        # for the download, a larger model and a busy host.
        if self.download_abandoned_folder_hours * 60 < 4 * self.download_max_duration_minutes:
            raise ValueError(
                f"{ENVIRONMENT_PREFIX}DOWNLOAD_ABANDONED_FOLDER_HOURS must be at least four times "
                f"{ENVIRONMENT_PREFIX}DOWNLOAD_MAX_DURATION_MINUTES"
            )
        return self

    @field_validator("job_heartbeat_seconds")
    @classmethod
    def _three_heartbeats_must_fit_in_a_lease(cls, value: float, info: ValidationInfo) -> float:
        lease_seconds = info.data.get("job_lease_seconds")
        if lease_seconds is not None and value * 3 > lease_seconds:
            raise ValueError("must be at most a third of NT2W_JOB_LEASE_SECONDS")
        return value

    @field_validator("job_retry_max_seconds")
    @classmethod
    def _must_not_be_shorter_than_the_first_delay(cls, value: int, info: ValidationInfo) -> int:
        base_seconds = info.data.get("job_retry_base_seconds")
        if base_seconds is not None and value < base_seconds:
            raise ValueError("must be at least NT2W_JOB_RETRY_BASE_SECONDS")
        return value


def load_settings() -> Settings:
    """Read the API's settings from the environment, or stop with the variables at fault."""
    return _load(Settings)


def load_job_settings() -> JobSettings:
    """Read the dispatcher's and workers' settings, or stop with the variables at fault."""
    return _load(JobSettings)


def _load[SettingsType: Settings](settings_type: type[SettingsType]) -> SettingsType:
    """Read settings of the given type, naming each invalid one without its value.

    Pydantic's own error repeats the rejected value, which for a database or
    Redis address includes the password, so it is replaced by a message that
    names only the variables and what is wrong with them.
    """
    try:
        return settings_type()
    except ValidationError as error:
        problems = [
            # A check across several settings has no single location; its
            # message names the variables itself.
            f"{ENVIRONMENT_PREFIX}{'_'.join(str(part) for part in detail['loc']).upper()}: {detail['msg']}"
            if detail["loc"]
            else detail["msg"]
            for detail in error.errors(include_input=False)
        ]
        raise SettingsError("Invalid configuration. " + "; ".join(problems)) from None
