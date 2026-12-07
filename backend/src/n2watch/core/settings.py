"""The backend's settings, read once from the environment and checked at start-up.

Every setting is an environment variable named N2WATCH_<FIELD>, listed in
.env.example. Nothing else in the backend reads the environment:
code is given a Settings object.
"""

from typing import Literal

from pydantic import Field, SecretStr, ValidationError, field_validator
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

    # Argon2id cost (spec section 17.2). The floor is OWASP's minimum; the
    # defaults are RFC 9106's second recommendation. Higher is slower to sign in.
    password_hash_time_cost: int = Field(default=3, ge=2, le=10)
    password_hash_memory_kib: int = Field(default=65_536, ge=19_456, le=1_048_576)
    password_hash_parallelism: int = Field(default=4, ge=1, le=16)

    session_lifetime_days: int = Field(default=14, ge=1, le=90)

    session_cookie_secure: bool = True
    """Send the session cookie over HTTPS only. Off only for plain HTTP on this machine."""

    login_failure_limit: int = Field(default=5, ge=1, le=100)
    """Failed sign-ins allowed for one username within the window before it is refused."""

    login_failure_window_minutes: int = Field(default=15, ge=1, le=1440)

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


def load_settings() -> Settings:
    """Read the settings from the environment, or stop with the variables at fault.

    Pydantic's own error repeats the rejected value, which for the database
    address includes the password, so it is replaced by a message that names
    only the variables and what is wrong with them.
    """
    try:
        return Settings()
    except ValidationError as error:
        problems = [
            f"{ENVIRONMENT_PREFIX}{'_'.join(str(part) for part in detail['loc']).upper()}: {detail['msg']}"
            for detail in error.errors(include_input=False)
        ]
        raise SettingsError("Invalid configuration. " + "; ".join(problems)) from None
