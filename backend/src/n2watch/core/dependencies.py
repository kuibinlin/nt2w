"""FastAPI dependencies shared by every feature's routes."""

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncEngine


def database_engine(request: Request) -> AsyncEngine:
    """The engine `create_app` made for this application."""
    engine: AsyncEngine = request.app.state.engine
    return engine
