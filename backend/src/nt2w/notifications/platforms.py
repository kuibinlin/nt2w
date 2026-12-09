"""The chat platforms NT2W sends to, and the one place that lists them (FR-15, ADR-0012).

Adding a platform is an adapter file with a `from_fields` and the Notifier
methods, one entry in `NOTIFIERS`, one value in `Platform`, and its tests.
"""

from collections.abc import Callable, Mapping
from enum import StrEnum

from nt2w.notifications.google_chat import GoogleChatNotifier
from nt2w.notifications.notifier import Notifier
from nt2w.notifications.slack import SlackNotifier
from nt2w.notifications.telegram import TelegramNotifier


class Platform(StrEnum):
    TELEGRAM = "telegram"
    GOOGLE_CHAT = "google_chat"
    SLACK = "slack"


NOTIFIERS: Mapping[Platform, Callable[[Mapping[str, str]], Notifier]] = {
    Platform.TELEGRAM: TelegramNotifier.from_fields,
    Platform.GOOGLE_CHAT: GoogleChatNotifier.from_fields,
    Platform.SLACK: SlackNotifier.from_fields,
}


def notifier_for(platform: Platform, fields: Mapping[str, str]) -> Notifier:
    """The platform's notifier for these fields.

    Raises:
        InvalidDestination: the fields are not a destination on that platform.
    """
    return NOTIFIERS[platform](fields)
