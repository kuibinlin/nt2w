"""Build the FastAPI application from its settings and each feature's routes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx2
from fastapi import Depends, FastAPI

from n2watch.accounts import admin_routes
from n2watch.accounts import routes as accounts_routes
from n2watch.accounts.passwords import PasswordHasher
from n2watch.channels import routes as channels_routes
from n2watch.channels.youtube import ChannelResolver, YtDlpChannelResolver
from n2watch.core.cross_site import refuse_cross_site_requests
from n2watch.core.database import create_database_engine
from n2watch.core.logging import configure_logging
from n2watch.core.problems import install_problem_handlers, problem_schema_responses
from n2watch.core.request_context import RequestContextMiddleware
from n2watch.core.settings import Settings, load_settings
from n2watch.core.sliding_window import SlidingWindowLimit
from n2watch.health import routes as health_routes
from n2watch.library import routes as library_routes
from n2watch.notifications import routes as notifications_routes
from n2watch.notifications.credentials import CredentialCipher
from n2watch.notifications.sending import platform_client
from n2watch.preferences import routes as preferences_routes
from n2watch.scheduling import routes as scheduling_routes
from n2watch.search import routes as search_routes


def create_app(
    settings: Settings,
    channel_resolver: ChannelResolver | None = None,
    notification_transport: httpx2.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Build the application.

    Tests pass a fake `channel_resolver` and a fake `notification_transport`;
    otherwise YouTube and the chat platforms are asked.
    """
    engine = create_database_engine(settings)
    notification_client = platform_client(
        settings.notification_timeout_seconds, notification_transport
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        await notification_client.aclose()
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
    app.state.login_attempts = SlidingWindowLimit(
        settings.login_failure_limit, timedelta(minutes=settings.login_failure_window_minutes)
    )
    # The same sliding window, with one key for every request for an account.
    app.state.registration_attempts = SlidingWindowLimit(
        settings.registration_limit, timedelta(minutes=settings.registration_window_minutes)
    )
    app.state.channel_resolver = channel_resolver or YtDlpChannelResolver(
        settings.channel_lookup_timeout_seconds
    )
    app.state.credential_cipher = (
        CredentialCipher(settings.notification_key) if settings.notification_key else None
    )
    app.state.platform_client = notification_client
    app.state.test_message_limit = SlidingWindowLimit(
        settings.notification_tests_per_hour, timedelta(hours=1)
    )
    app.add_middleware(RequestContextMiddleware)
    install_problem_handlers(app)
    app.include_router(health_routes.router)
    app.include_router(accounts_routes.router)
    app.include_router(admin_routes.router)
    app.include_router(channels_routes.router)
    app.include_router(library_routes.router)
    app.include_router(notifications_routes.router)
    app.include_router(search_routes.router)
    app.include_router(scheduling_routes.router)
    app.include_router(preferences_routes.router)
    return app


def create_app_from_environment() -> FastAPI:
    """Build the application with settings from the environment (uvicorn --factory)."""
    settings = load_settings()
    configure_logging(settings)
    return create_app(settings)
