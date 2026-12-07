"""Build the FastAPI application from its settings and each feature's routes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import Depends, FastAPI

from n2watch.accounts import admin_routes
from n2watch.accounts import routes as accounts_routes
from n2watch.accounts.login_attempts import LoginAttempts
from n2watch.accounts.passwords import PasswordHasher
from n2watch.channels import routes as channels_routes
from n2watch.channels.youtube import ChannelResolver, YtDlpChannelResolver
from n2watch.core.cross_site import refuse_cross_site_requests
from n2watch.core.database import create_database_engine
from n2watch.core.logging import configure_logging
from n2watch.core.problems import install_problem_handlers, problem_schema_responses
from n2watch.core.request_context import RequestContextMiddleware
from n2watch.core.settings import Settings, load_settings
from n2watch.health import routes as health_routes


def create_app(settings: Settings, channel_resolver: ChannelResolver | None = None) -> FastAPI:
    """Build the application. Tests pass a fake `channel_resolver`; otherwise YouTube is asked."""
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
        dependencies=[Depends(refuse_cross_site_requests)],
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.password_hasher = PasswordHasher(settings)
    app.state.login_attempts = LoginAttempts(
        settings.login_failure_limit, timedelta(minutes=settings.login_failure_window_minutes)
    )
    # The same sliding window, with one key for every request for an account.
    app.state.registration_attempts = LoginAttempts(
        settings.registration_limit, timedelta(minutes=settings.registration_window_minutes)
    )
    app.state.channel_resolver = channel_resolver or YtDlpChannelResolver(
        settings.channel_lookup_timeout_seconds
    )
    app.add_middleware(RequestContextMiddleware)
    install_problem_handlers(app)
    app.include_router(health_routes.router)
    app.include_router(accounts_routes.router)
    app.include_router(admin_routes.router)
    app.include_router(channels_routes.router)
    return app


def create_app_from_environment() -> FastAPI:
    """Build the application with settings from the environment (uvicorn --factory)."""
    settings = load_settings()
    configure_logging(settings)
    return create_app(settings)
