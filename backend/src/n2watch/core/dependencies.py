"""FastAPI dependencies shared by every feature's routes."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from n2watch.core.settings import Settings


def database_engine(request: Request) -> AsyncEngine:
    """The engine `create_app` made for this application."""
    engine: AsyncEngine = request.app.state.engine
    return engine


async def database_session(
    engine: Annotated[AsyncEngine, Depends(database_engine)],
) -> AsyncIterator[AsyncSession]:
    """One session for the request. Service functions begin and commit their own transactions."""
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session


def app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


DatabaseSession = Annotated[AsyncSession, Depends(database_session)]
AppSettings = Annotated[Settings, Depends(app_settings)]
