"""The Admin jobs overview (`GET /admin/jobs`) and the metrics (`GET /metrics`), for administrators (spec §17.8, ADR-0021).

`/metrics` may also be read with `Authorization: Bearer <NT2W_METRICS_TOKEN>`,
for an operator's Prometheus, which has no session. A request that gives a
token is judged by the token alone: a wrong one is refused, whatever cookie
comes with it. With no token configured, every request that gives one is refused.
"""

import secrets
from dataclasses import asdict
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response
from prometheus_client import CONTENT_TYPE_LATEST

from nt2w.accounts.sessions import (
    AdminUser,
    SessionToken,
    administrator,
    current_user,
    signed_in_user,
)
from nt2w.core.dependencies import AppSettings, DatabaseSession
from nt2w.core.problems import ProblemCode, ProblemError
from nt2w.operations import overview
from nt2w.operations.metrics import metrics_text
from nt2w.operations.schemas import JobsOverviewResponse

BEARER_PREFIX = "Bearer "

admin_router = APIRouter(
    prefix="/admin", tags=["administration"], dependencies=[Depends(administrator)]
)
metrics_router = APIRouter()


@admin_router.get("/jobs")
async def jobs_overview(
    user: AdminUser, session: DatabaseSession, settings: AppSettings
) -> JobsOverviewResponse:
    try:
        jobs = await overview.jobs_overview(session, user, settings)
    except overview.NotPermitted:
        raise ProblemError(
            HTTPStatus.FORBIDDEN, ProblemCode.NOT_PERMITTED, "Only an administrator may do this."
        ) from None
    return JobsOverviewResponse.model_validate(asdict(jobs))


# Text for Prometheus, not JSON: kept out of the API schema the frontend's types come from.
@metrics_router.get("/metrics", include_in_schema=False)
async def metrics(
    session: DatabaseSession,
    settings: AppSettings,
    authorization: Annotated[str | None, Header()] = None,
    token: SessionToken = None,
) -> Response:
    if authorization is not None:
        configured = settings.metrics_token
        given = authorization.removeprefix(BEARER_PREFIX)
        is_bearer = authorization.startswith(BEARER_PREFIX) and given != ""
        if not (
            configured
            and is_bearer
            and secrets.compare_digest(given.encode(), configured.get_secret_value().encode())
        ):
            raise ProblemError(
                HTTPStatus.UNAUTHORIZED,
                ProblemCode.NOT_AUTHENTICATED,
                "Give the metrics token, or sign in as an administrator.",
            )
    else:
        await administrator(await current_user(await signed_in_user(session, token)))
    jobs = await overview.read_overview(session, settings)
    return Response(
        metrics_text(jobs),
        media_type=CONTENT_TYPE_LATEST,
        headers={"Cache-Control": "no-store"},
    )
