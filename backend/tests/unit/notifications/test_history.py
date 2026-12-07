"""WI-022 C5: how a video stands to the user's first sync of its channel (ADR-0018)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from n2watch.discovery.windows import Publication, SyncWindow
from n2watch.notifications.history import DeliveryKind, delivery_kind

# Followed on 7 Dec 2026 at 20:46 in Singapore: the window of AC-02.
WINDOW = SyncWindow(
    start=datetime(2026, 12, 4, 16, 0, tzinfo=UTC), end=datetime(2026, 12, 7, 12, 46, tzinfo=UTC)
)


@pytest.mark.parametrize(
    ("publication", "kind"),
    [
        (Publication.exact(WINDOW.start - timedelta(seconds=1)), DeliveryKind.HISTORICAL),
        (Publication.exact(WINDOW.start), DeliveryKind.INITIAL),
        (Publication.exact(WINDOW.end - timedelta(seconds=1)), DeliveryKind.INITIAL),
        (Publication.exact(WINDOW.end), DeliveryKind.NEW),
        # A date alone could be any moment of that date in any zone (ADR-0011).
        (Publication.date_only(date(2026, 12, 1)), DeliveryKind.HISTORICAL),
        (Publication.date_only(date(2026, 12, 4)), DeliveryKind.INITIAL),
        (Publication.date_only(date(2026, 12, 7)), DeliveryKind.INITIAL),
        (Publication.date_only(date(2026, 12, 9)), DeliveryKind.NEW),
    ],
)
def test_c5_a_video_is_historical_before_the_first_sync_window_initial_in_it_and_new_after(
    publication: Publication, kind: DeliveryKind
) -> None:
    assert delivery_kind(publication, WINDOW) == kind


def test_c5_without_a_first_sync_on_record_every_video_is_new() -> None:
    old = Publication.exact(datetime(2020, 1, 1, tzinfo=UTC))

    assert delivery_kind(old, None) == DeliveryKind.NEW
