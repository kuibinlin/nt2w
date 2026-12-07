"""The database engine, and the declarative base that every feature's tables use."""

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from n2watch.core.settings import Settings

# Constraint names Alembic can rely on when a later migration alters or drops
# a constraint; without them PostgreSQL invents names that differ per database.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def create_database_engine(settings: Settings) -> AsyncEngine:
    """Create the process's one engine. It connects lazily, on first use."""
    return create_async_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        # Keep bound values (an email, a password hash) out of error messages,
        # which end up in logs.
        hide_parameters=True,
    )
