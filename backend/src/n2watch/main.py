"""Build the FastAPI application from its settings and each feature's routes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from n2watch.core.database import create_database_engine
from n2watch.core.settings import Settings, load_settings
from n2watch.health import routes as health_routes


def create_app(settings: Settings) -> FastAPI:
    engine = create_database_engine(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

    app = FastAPI(title="N2Watch", lifespan=lifespan)
    app.state.engine = engine
    app.include_router(health_routes.router)
    return app


def create_app_from_environment() -> FastAPI:
    """Build the application with settings from the environment (uvicorn --factory)."""
    return create_app(load_settings())
