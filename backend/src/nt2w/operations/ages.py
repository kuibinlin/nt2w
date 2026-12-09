"""How long ago something happened, measured by PostgreSQL's clock, as every process reading it agrees."""

from datetime import datetime

from sqlalchemy import Float, SQLColumnExpression, cast, extract, func
from sqlalchemy.sql.elements import ColumnElement


def seconds_since(moment: SQLColumnExpression[datetime]) -> ColumnElement[float]:
    """How long ago `moment` was, in seconds; NULL when `moment` is NULL."""
    return cast(extract("epoch", func.now() - moment), Float)
