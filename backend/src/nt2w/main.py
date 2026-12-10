"""Build the FastAPI application from its settings and each feature's routes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx2
import structlog
from fastapi import Depends, FastAPI

from nt2w.accounts import admin_routes
from nt2w.accounts import routes as accounts_routes
from nt2w.accounts.passwords import PasswordHasher
from nt2w.channels import routes as channels_routes
from nt2w.channels.youtube import ChannelResolver, YtDlpChannelResolver
from nt2w.core.client_limits import ClientRequestCounter
from nt2w.core.cross_site import refuse_cross_site_requests
from nt2w.core.database import create_database_engine
from nt2w.core.logging import configure_logging
from nt2w.core.problems import install_problem_handlers, problem_schema_responses
from nt2w.core.request_context import RequestContextMiddleware
from nt2w.core.settings import ENVIRONMENT_PREFIX, Settings, SettingsError, load_settings
from nt2w.core.sliding_window import SlidingWindowLimit
from nt2w.health import routes as health_routes
from nt2w.library import routes as library_routes
from nt2w.notifications import routes as notifications_routes
from nt2w.notifications.credentials import CredentialCipher
from nt2w.notifications.sending import platform_client
from nt2w.operations import routes as operations_routes
from nt2w.preferences import routes as preferences_routes
from nt2w.retention import routes as retention_routes
from nt2w.scheduling import routes as scheduling_routes
from nt2w.search import routes as search_routes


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
    client_request_counter = (
        ClientRequestCounter.connect(settings.redis_url.get_secret_value())
        if settings.redis_url
        else None
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        if client_request_counter is not None:
            await client_request_counter.close()
        await notification_client.aclose()
        await engine.dispose()

    # No /docs, /redoc or /openapi.json: they would be served on the app's own
    # origin through /api, load scripts from a CDN, and list every route to anyone.
    # The frontend's types are generated from app.openapi() instead (openapi.py).
    app = FastAPI(
        title="NT2W",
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
    # Unlike sign-in attempts, counted per username, every request for an account
    # is counted under one key (accounts/routes.py).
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
    # Per-client limits (ADR-0020). None without Redis, as in tests not about the
    # limits: then no per-client limit applies.
    app.state.client_request_counter = client_request_counter
    app.state.test_message_limit = SlidingWindowLimit(
        settings.notification_tests_per_hour, timedelta(hours=1)
    )
    app.add_middleware(RequestContextMiddleware)
    install_problem_handlers(app)
    app.include_router(health_routes.router)
    app.include_router(accounts_routes.router)
    app.include_router(admin_routes.router)
    app.include_router(retention_routes.router)
    app.include_router(channels_routes.router)
    app.include_router(library_routes.router)
    app.include_router(notifications_routes.router)
    app.include_router(search_routes.router)
    app.include_router(scheduling_routes.router)
    app.include_router(preferences_routes.router)
    app.include_router(operations_routes.admin_router)
    app.include_router(operations_routes.metrics_router)
    return app


def create_app_from_environment() -> FastAPI:
    """Build the application with settings from the environment (uvicorn --factory).

    Raises:
        SettingsError: a setting is missing or invalid, NT2W_REDIS_URL included,
            which the API needs for its per-client limits.
    """
    settings = load_settings()
    if settings.redis_url is None:
        raise SettingsError(
            f"Invalid configuration. {ENVIRONMENT_PREFIX}REDIS_URL: the API counts "
            "request limits in Redis and needs its address"
        )
    configure_logging(settings)
    if settings.trusted_proxy_hops == 0:
        structlog.stdlib.get_logger(__name__).warning(
            "sign-in and registration are not counted per client: "
            f"{ENVIRONMENT_PREFIX}TRUSTED_PROXY_HOPS is 0, so clients cannot be told apart; "
            "behind a reverse proxy, set it to 1"
        )
    return create_app(settings)
