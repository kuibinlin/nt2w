"""Channels no one follows, and purging one: for administrators only (spec section 11, ADR-0019).

The router takes `AdminUser` for every route, so a route added later cannot
forget it, and the service checks again.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from http import HTTPStatus

from fastapi import APIRouter, Depends

from nt2w.accounts.administration import NotPermitted
from nt2w.accounts.sessions import AdminUser, administrator
from nt2w.core.dependencies import DatabaseSession
from nt2w.core.ids import parse_resource_id
from nt2w.core.problems import ProblemCode, ProblemError
from nt2w.retention import service
from nt2w.retention.schemas import UnreferencedChannel, UnreferencedChannelList

router = APIRouter(
    prefix="/admin/unreferenced-channels",
    tags=["administration"],
    dependencies=[Depends(administrator)],
)


@router.get("")
async def list_unreferenced_channels(
    user: AdminUser, session: DatabaseSession
) -> UnreferencedChannelList:
    with _as_problems():
        channels = await service.list_unreferenced_channels(session, user)
    return UnreferencedChannelList(
        channels=[
            UnreferencedChannel.model_validate(channel, from_attributes=True)
            for channel in channels
        ]
    )


@router.delete("/{channel_id}", status_code=HTTPStatus.NO_CONTENT)
async def purge_channel(channel_id: str, user: AdminUser, session: DatabaseSession) -> None:
    """Delete the channel and its videos, transcripts, summaries, deliveries and jobs, for good."""
    with _as_problems():
        parsed_id = parse_resource_id(channel_id)
        if parsed_id is None:
            raise service.ChannelNotFound
        await service.purge_channel(session, user, parsed_id)


@contextmanager
def _as_problems() -> Iterator[None]:
    """Answer the retention service's refusals as problems."""
    try:
        yield
    except NotPermitted:
        raise ProblemError(
            HTTPStatus.FORBIDDEN, ProblemCode.NOT_PERMITTED, "Only an administrator may do this."
        ) from None
    except service.ChannelNotFound:
        raise ProblemError(
            HTTPStatus.NOT_FOUND, ProblemCode.NOT_FOUND, "There is no such channel."
        ) from None
    except service.ChannelFollowed:
        raise ProblemError(
            HTTPStatus.CONFLICT,
            ProblemCode.CHANNEL_FOLLOWED,
            "Someone follows this channel now, so it was kept.",
        ) from None
