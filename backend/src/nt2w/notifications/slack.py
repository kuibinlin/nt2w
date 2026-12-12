"""Slack incoming webhooks: POST {"text": …} to https://hooks.slack.com/services/T…/B…/… (FR-15).

Slack reads `<…>` in a message's text as a mention (`<!here>`, `<@U…>`) or a
link, and `&`, `<` and `>` must be escaped to be shown as written; its
formatting (`*bold*`, `_italic_`) is switched off with `mrkdwn: false`.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

import httpx2

from nt2w.notifications.notifier import (
    InvalidDestination,
    PlatformRequest,
    ending,
    read_fields,
)
from nt2w.notifications.webhook_urls import split_platform_url

HOST = "hooks.slack.com"

# /services/<workspace ID>/<webhook ID>/<secret>; the IDs are Slack's upper-case
# letters and digits. Nothing else on this host is an incoming webhook.
WEBHOOK_PATH = re.compile(r"/services/([A-Z0-9]{6,20})/([A-Z0-9]{6,20})/([A-Za-z0-9]{16,64})")


@dataclass(frozen=True)
class SlackNotifier:
    workspace_id: str
    webhook_id: str
    secret: str

    platform_name = "Slack"
    host = HOST
    # Slack recommends at most 4,000 characters in a message's text.
    max_message_length = 4000

    @classmethod
    def from_fields(cls, fields: Mapping[str, str]) -> SlackNotifier:
        """Raises InvalidDestination: the URL is not one of Slack's incoming webhooks."""
        webhook_url = read_fields(fields, {"webhook_url": "Paste the webhook URL."})["webhook_url"]
        parts = split_platform_url(webhook_url, HOST, "Slack", path_shown="/services/")
        path = WEBHOOK_PATH.fullmatch(parts.path)
        if path is None or parts.query:
            raise InvalidDestination(
                {
                    "webhook_url": "This is not a Slack incoming webhook URL. It looks like "
                    "https://hooks.slack.com/services/T…/B…/…"
                }
            )
        return cls(*path.groups())

    def _url(self) -> str:
        return f"https://{HOST}/services/{self.workspace_id}/{self.webhook_id}/{self.secret}"

    def credentials(self) -> dict[str, str]:
        return {"webhook_url": self._url()}

    def secrets(self) -> list[str]:
        return [self._url(), self.secret]

    def hint(self) -> str:
        return f"Webhook ending {ending(self.secret)}"

    def escaped(self, text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def message_request(self, text: str) -> PlatformRequest:
        # Plain text, and no previews: the first link in the text is not always ours to show.
        body = {"text": text, "mrkdwn": False, "unfurl_links": False, "unfurl_media": False}
        return PlatformRequest(httpx2.URL(self._url()), body)

    def provider_says(self, response: httpx2.Response) -> str:
        # Slack answers a refusal with a short code in plain text: "invalid_payload", "no_service".
        return response.text

    def retry_after_seconds(self, response: httpx2.Response) -> int | None:
        return None  # Slack says it in the Retry-After header only.
