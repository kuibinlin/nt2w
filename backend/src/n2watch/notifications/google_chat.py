"""Google Chat incoming webhooks: POST {"text": …} to a space's webhook URL (FR-15).

The URL Google Chat gives is
https://chat.googleapis.com/v1/spaces/<space>/messages?key=<key>&token=<token>;
the token is the secret.

Google Chat reads `<users/all>` and `<users/…>` in a message's text as
mentions and `<url|text>` as a link. It documents no escape for them, so an
invisible word joiner is put after every `<`, which no such syntax allows.
Its emphasis (`*bold*`, `_italic_`) cannot reach anyone and is left alone.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import parse_qsl, quote

import httpx2

from n2watch.notifications.notifier import (
    InvalidDestination,
    PlatformRequest,
    ending,
    read_fields,
)
from n2watch.notifications.webhook_urls import split_platform_url

HOST = "chat.googleapis.com"

WEBHOOK_PATH = re.compile(r"/v1/spaces/([A-Za-z0-9_-]{1,64})/messages")
KEY = re.compile(r"[A-Za-z0-9_-]{1,128}")
TOKEN = re.compile(r"[A-Za-z0-9_=-]{1,256}")

NOT_A_WEBHOOK = (
    "This is not a Google Chat webhook URL. It looks like "
    "https://chat.googleapis.com/v1/spaces/…/messages?key=…&token=…"
)


@dataclass(frozen=True)
class GoogleChatNotifier:
    space: str
    key: str
    token: str

    platform_name = "Google Chat"
    host = HOST
    # Kept under 4,000 characters, within what Google Chat takes in a message's text.
    max_message_length = 4000

    @classmethod
    def from_fields(cls, fields: Mapping[str, str]) -> GoogleChatNotifier:
        """Raises InvalidDestination: the URL is not a Google Chat space's webhook."""
        webhook_url = read_fields(fields, {"webhook_url": "Paste the webhook URL."})["webhook_url"]
        parts = split_platform_url(webhook_url, HOST, "Google Chat")
        path = WEBHOOK_PATH.fullmatch(parts.path)
        try:
            query = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True)
        except ValueError:
            raise InvalidDestination({"webhook_url": NOT_A_WEBHOOK}) from None
        # Exactly one key and one token, and nothing else.
        parameters = dict(query)
        has_exact_query = len(query) == 2 and parameters.keys() == {"key", "token"}
        if (
            path is None
            or not has_exact_query
            or not KEY.fullmatch(parameters["key"])
            or not TOKEN.fullmatch(parameters["token"])
        ):
            raise InvalidDestination({"webhook_url": NOT_A_WEBHOOK})
        return cls(path.group(1), parameters["key"], parameters["token"])

    def _url(self) -> str:
        query = f"key={self.key}&token={quote(self.token, safe='')}"
        return f"https://{HOST}/v1/spaces/{self.space}/messages?{query}"

    def credentials(self) -> dict[str, str]:
        return {"webhook_url": self._url()}

    def secrets(self) -> list[str]:
        return [self._url(), self.token, quote(self.token, safe="")]

    def hint(self) -> str:
        return f"Space {self.space}, webhook ending {ending(self.token)}"

    def escaped(self, text: str) -> str:
        return text.replace("<", "<\u2060")

    def message_request(self, text: str) -> PlatformRequest:
        return PlatformRequest(httpx2.URL(self._url()), {"text": text})

    def provider_says(self, response: httpx2.Response) -> str:
        # Google's APIs answer {"error": {"message": "…"}}; anything else is shown as Google wrote it.
        try:
            message = response.json()["error"]["message"]
        except ValueError, KeyError, TypeError:
            return response.text
        return message if isinstance(message, str) else response.text

    def retry_after_seconds(self, response: httpx2.Response) -> int | None:
        return None  # Google says it in the Retry-After header, if at all.
