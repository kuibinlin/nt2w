"""The database engine, and what every feature's tables are built from.

That is the declarative base and the column type for an enumeration.
"""

from enum import StrEnum

from sqlalchemy import Enum, MetaData
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from nt2w.core.settings import Settings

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


def stored_as_values(enum: type[StrEnum], name: str, length: int = 16) -> Enum:
    """A column type for an enumeration: text, with a check that it is one of the values.

    Not a PostgreSQL enum type, which is harder to change. The check is named
    `ck_<table>_<name>`: the naming convention adds the prefix, so the
    migration writes `name` as it is given here, without it.
    """
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [member.value for member in members],
    )


def create_database_engine(settings: Settings) -> AsyncEngine:
    """Create the process's one engine. It connects lazily, on first use."""
    return create_async_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        # Keep bound values (an email, a password hash) out of error messages,
        # which end up in logs.
        hide_parameters=True,
    )
