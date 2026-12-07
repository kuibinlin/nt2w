"""Build the FastAPI application from its settings and each feature's routes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from n2watch.core.database import create_database_engine
from n2watch.core.logging import configure_logging
from n2watch.core.problems import install_problem_handlers, problem_schema_responses
from n2watch.core.request_context import RequestContextMiddleware
from n2watch.core.settings import Settings, load_settings
from n2watch.health import routes as health_routes


def create_app(settings: Settings) -> FastAPI:
    engine = create_database_engine(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

    # No /docs, /redoc or /openapi.json: they would be served on the app's own
    # origin through /api, load scripts from a CDN, and list every route to anyone.
    # The frontend's types are generated from app.openapi() instead (M1 slice 3).
    app = FastAPI(
        title="N2Watch",
        lifespan=lifespan,
        responses=problem_schema_responses(),
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.engine = engine
    app.add_middleware(RequestContextMiddleware)
    install_problem_handlers(app)
    app.include_router(health_routes.router)
    return app


def create_app_from_environment() -> FastAPI:
    """Build the application with settings from the environment (uvicorn --factory)."""
    settings = load_settings()
    configure_logging(settings)
    return create_app(settings)
