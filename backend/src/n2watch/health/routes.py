"""GET /health: whether the API is up and can reach its database.

Compose's health check for the api container calls this route, and so can an
operator through the web address (/api/health).
"""

import asyncio
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from n2watch.core.dependencies import database_engine

# Short enough that a health check never hangs on an unreachable database.
DATABASE_CHECK_TIMEOUT_SECONDS = 2

logger = structlog.stdlib.get_logger(__name__)
router = APIRouter()


class HealthReport(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["ok", "unavailable"]


@router.get("/health", responses={503: {"model": HealthReport}})
async def health(
    response: Response, engine: Annotated[AsyncEngine, Depends(database_engine)]
) -> HealthReport:
    if not await _database_answers(engine):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthReport(status="unavailable", database="unavailable")
    return HealthReport(status="ok", database="ok")


async def _database_answers(engine: AsyncEngine) -> bool:
    try:
        async with asyncio.timeout(DATABASE_CHECK_TIMEOUT_SECONDS), engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except (OSError, SQLAlchemyError, TimeoutError) as error:
        # The error's text can name the host; its type is enough to act on.
        logger.warning("database health check failed", error_type=type(error).__name__)
        return False
    return True
