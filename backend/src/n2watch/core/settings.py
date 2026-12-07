"""The backend's settings, read once from the environment and checked at start-up.

Every setting is an environment variable named N2WATCH_<FIELD>, listed in
.env.example. Nothing else in the backend reads the environment:
code is given a Settings object.
"""

from typing import Literal

from pydantic import Field, HttpUrl, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ENVIRONMENT_PREFIX = "N2WATCH_"

# The async psycopg 3 driver (spec section 17.1). Alembic uses the same
# address with a synchronous engine, which this driver also supports.
DATABASE_DRIVER = "postgresql+psycopg"

# The API container may use 512 MiB (compose.yaml); password hashes running at
# once may take this much of it.
PASSWORD_HASH_MEMORY_BUDGET_KIB = 384 * 1024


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

    # The summary model (FR-11, ADR-0005): a local Ollama through its
    # OpenAI-compatible API. No model is chosen until it is measured (OD-12).
    summary_base_url: HttpUrl = HttpUrl("http://ollama:11434/v1")
    summary_model: str | None = Field(default=None, min_length=1)
    """The model's name on the server, quantisation included (an Ollama tag). Summaries wait until it is set."""

    summary_context_tokens: int = Field(default=8192, ge=8192, le=1_048_576)
    """The context the server gives the model; prompts are sized to fit it.

    Below 8192, notes on a long transcript might not fit two to a prompt to be combined.
    """

    summary_timeout_seconds: int = Field(default=600, ge=10, le=7200)
    """How long one reply from the model may take."""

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
            # A check across several settings has no single location; its
            # message names the variables itself.
            f"{ENVIRONMENT_PREFIX}{'_'.join(str(part) for part in detail['loc']).upper()}: {detail['msg']}"
            if detail["loc"]
            else detail["msg"]
            for detail in error.errors(include_input=False)
        ]
        raise SettingsError("Invalid configuration. " + "; ".join(problems)) from None
