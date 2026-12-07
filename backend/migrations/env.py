"""How Alembic connects to the database and finds the tables it compares against.

Migrations run as the one-shot `migrate` job before the API starts (spec
section 17.1); the API itself never migrates. The address comes from the
backend's settings, or from settings a test passes in `config.attributes`.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from n2watch.core.database import Base
from n2watch.core.settings import Settings, load_settings

# Tests set configure_logger to False: fileConfig would replace the logging
# handlers that pytest uses to capture output.
config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

settings: Settings = config.attributes.get("settings") or load_settings()


def run_migrations() -> None:
    # A synchronous engine: migrations are run one at a time, and the psycopg
    # driver serves both kinds of engine from the same address.
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline (--sql) migrations are not supported; run against a database.")
run_migrations()
