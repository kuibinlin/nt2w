"""The Telegram Bot API: POST {"chat_id", "text"} to https://api.telegram.org/bot<token>/sendMessage (FR-15).

The bot token is the secret, and it is part of the URL. Messages are sent
without `parse_mode`, so Telegram reads no markup or entities in them.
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

HOST = "api.telegram.org"

# "<bot ID>:<secret>", as BotFather gives it. ASCII classes, not \d or \w,
# which would also match other scripts' digits and letters.
BOT_TOKEN = re.compile(r"[0-9]{1,20}:[A-Za-z0-9_-]{30,64}")
# A chat's number (negative for groups and channels), or a public channel's @name.
CHAT_ID = re.compile(r"-?[0-9]{1,20}|@[A-Za-z][A-Za-z0-9_]{3,31}")


@dataclass(frozen=True)
class TelegramNotifier:
    bot_token: str
    chat_id: str

    platform_name = "Telegram"
    host = HOST
    # Telegram's documented limit for a message's text.
    max_message_length = 4096

    @classmethod
    def from_fields(cls, fields: Mapping[str, str]) -> TelegramNotifier:
        """Raises InvalidDestination: the token or the chat ID is not in Telegram's format."""
        given = read_fields(
            fields, {"bot_token": "Enter the bot token.", "chat_id": "Enter the chat ID."}
        )
        errors = {}
        if not BOT_TOKEN.fullmatch(given["bot_token"]):
            errors["bot_token"] = (
                "This is not a bot token. BotFather gives it as a number, a colon and "
                "a long code, such as 123456789:AA…"
            )
        if not CHAT_ID.fullmatch(given["chat_id"]):
            errors["chat_id"] = (
                "Enter the chat's number, such as -1001234567890, or a public channel's @name."
            )
        if errors:
            raise InvalidDestination(errors)
        return cls(given["bot_token"], given["chat_id"])

    def credentials(self) -> dict[str, str]:
        return {"bot_token": self.bot_token, "chat_id": self.chat_id}

    def secrets(self) -> list[str]:
        return [self.bot_token, self.bot_token.partition(":")[2]]

    def hint(self) -> str:
        return f"Chat {self.chat_id}, bot token ending {ending(self.bot_token)}"

    def escaped(self, text: str) -> str:
        # Without a parse mode Telegram reads no markup. A mention needs a bare
        # `@`, and `message.py` has already put a word joiner after each one.
        return text

    def message_request(self, text: str) -> PlatformRequest:
        url = httpx2.URL(f"https://{HOST}/bot{self.bot_token}/sendMessage")
        # No preview: the first link in the text is not always ours to show.
        body = {
            "chat_id": self.chat_id,
            "text": text,
            "link_preview_options": {"is_disabled": True},
        }
        return PlatformRequest(url, body)

    def provider_says(self, response: httpx2.Response) -> str:
        # Telegram answers {"ok": false, "description": "Bad Request: chat not found"}.
        try:
            description = response.json()["description"]
        except ValueError, KeyError, TypeError:
            return response.text
        return description if isinstance(description, str) else response.text

    def retry_after_seconds(self, response: httpx2.Response) -> int | None:
        # A 429 says {"ok": false, "parameters": {"retry_after": 35}}, often without a header.
        try:
            seconds = response.json()["parameters"]["retry_after"]
        except ValueError, KeyError, TypeError:
            return None
        return seconds if type(seconds) is int and seconds >= 0 else None
