"""How a video stands to a user's first sync of its channel: new, initial or historical (ADR-0018).

The history policy reads it: messages about new videos are always sent,
about videos inside the first sync window unless the operator turned that off,
and about older ones, found by a check of past dates, only if the operator
turned that on. It is decided from the video's publication and the user's
first sync window alone, so it does not matter whose run found the video.
Pure: no database, web or queue.
"""

from enum import StrEnum

from n2watch.discovery.windows import Publication, SyncWindow


class DeliveryKind(StrEnum):
    NEW = "new"
    """Published after the user's first sync window: a new upload."""
    INITIAL = "initial"
    """Published inside the user's first sync window."""
    HISTORICAL = "historical"
    """Published before it: found by a check of past dates."""


def delivery_kind(publication: Publication, first_sync_window: SyncWindow | None) -> DeliveryKind:
    """New after the window, initial inside it, historical before it.

    A date-only publication is given the benefit of the doubt, as discovery
    gives it (ADR-0011): it is historical only if no moment of its date, in
    any time zone, could fall inside or after the window. Without a first
    sync window on record every video counts as new.
    """
    if first_sync_window is None:
        return DeliveryKind.NEW
    if publication.latest_possible < first_sync_window.start:
        return DeliveryKind.HISTORICAL
    if publication.earliest_possible < first_sync_window.end:
        return DeliveryKind.INITIAL
    return DeliveryKind.NEW
