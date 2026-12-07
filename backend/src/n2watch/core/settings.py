"""The backend's settings, read once from the environment and checked at start-up.

Every setting is an environment variable named N2WATCH_<FIELD>, listed in
.env.example. Nothing else in the backend reads the environment:
code is given a Settings object.
"""

from typing import Literal

from pydantic import Field, SecretStr, ValidationError, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ENVIRONMENT_PREFIX = "N2WATCH_"

# The async psycopg 3 driver (spec section 17.1). Alembic uses the same
# address with a synchronous engine, which this driver also supports.
DATABASE_DRIVER = "postgresql+psycopg"


class SettingsError(Exception):
    """The environment is missing a setting or holds an invalid one."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix=ENVIRONMENT_PREFIX)

    database_url: SecretStr
    """For example postgresql+psycopg://user:password@host:5432/name."""

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    log_format: Literal["json", "console"] = "json"
    """json for the running stack; console for reading by eye during development."""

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


class JobSettings(Settings):
    """Settings of the processes that run jobs: the dispatcher and the workers.

    The API writes jobs to PostgreSQL only, so it needs none of these. The
    defaults and their reasons are in ADR-0005 (OD-11).
    """

    redis_url: SecretStr
    """For example redis://:password@redis:6379/0. Redis carries job messages only."""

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

    @field_validator("redis_url")
    @classmethod
    def _must_be_a_redis_address(cls, value: SecretStr) -> SecretStr:
        scheme = value.get_secret_value().partition("://")[0]
        if scheme not in ("redis", "rediss"):
            raise ValueError("must start with redis:// or rediss://")
        return value

    @field_validator("job_heartbeat_seconds")
    @classmethod
    def _three_heartbeats_must_fit_in_a_lease(cls, value: float, info: ValidationInfo) -> float:
        lease_seconds = info.data.get("job_lease_seconds")
        if lease_seconds is not None and value * 3 > lease_seconds:
            raise ValueError("must be at most a third of N2WATCH_JOB_LEASE_SECONDS")
        return value

    @field_validator("job_retry_max_seconds")
    @classmethod
    def _must_not_be_shorter_than_the_first_delay(cls, value: int, info: ValidationInfo) -> int:
        base_seconds = info.data.get("job_retry_base_seconds")
        if base_seconds is not None and value < base_seconds:
            raise ValueError("must be at least N2WATCH_JOB_RETRY_BASE_SECONDS")
        return value


def load_settings() -> Settings:
    """Read the API's settings from the environment, or stop with the variables at fault."""
    return _load(Settings)


def load_job_settings() -> JobSettings:
    """Read the dispatcher's and workers' settings, or stop with the variables at fault."""
    return _load(JobSettings)


def _load[SettingsType: Settings](settings_type: type[SettingsType]) -> SettingsType:
    """Read settings of the given type.

    Pydantic's own error repeats the rejected value, which for a database or
    Redis address includes the password, so it is replaced by a message that
    names only the variables and what is wrong with them.
    """
    try:
        return settings_type()
    except ValidationError as error:
        problems = [
            f"{ENVIRONMENT_PREFIX}{'_'.join(str(part) for part in detail['loc']).upper()}: {detail['msg']}"
            for detail in error.errors(include_input=False)
        ]
        raise SettingsError("Invalid configuration. " + "; ".join(problems)) from None
