"""The seam to the chat platforms: what a notifier is, and what sending one message can come to.

A notifier holds one destination's checked credentials. It is built by its
platform's `from_fields`, from what a user typed or from what was decrypted
before a send, so that the check at input is also the check at send time
(spec §17.7). It says where and what to send; `sending.py` sends it.
The platforms are listed in `platforms.py`.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

import httpx2


class InvalidDestination(ValueError):
    """What a user gave for a destination cannot be used.

    `errors` maps each field at fault to a message for people. A message never
    repeats what was typed, which may be a secret or a hostile address.
    """

    def __init__(self, errors: Mapping[str, str]) -> None:
        super().__init__("invalid destination: " + ", ".join(errors))
        self.errors = dict(errors)


@dataclass(frozen=True)
class PlatformRequest:
    """One HTTPS POST of a JSON body to the platform."""

    url: httpx2.URL
    body: Mapping[str, object]


class Notifier(Protocol):
    platform_name: str
    """The platform as people call it: "Telegram"."""

    host: str
    """The only host this notifier may send to."""

    max_message_length: int
    """The longest message the platform accepts, in UTF-16 code units: Telegram counts that way, and the other platforms are given a value below their own limits."""

    def credentials(self) -> dict[str, str]:
        """The fields that are encrypted at rest; `from_fields` rebuilds this notifier from them."""
        ...

    def secrets(self) -> list[str]:
        """Every form in which the credentials' secret could appear, to hide it from what is shown."""
        ...

    def hint(self) -> str:
        """Enough to recognise the destination by, without its secret: "Webhook ending …wxyz"."""
        ...

    def escaped(self, text: str) -> str:
        """Plain text as the platform must receive it to show it as written: none of it read as markup, a mention or a link."""
        ...

    def message_request(self, text: str) -> PlatformRequest:
        """The request that posts `text`, already `escaped`, as a plain message."""
        ...

    def retry_after_seconds(self, response: httpx2.Response) -> int | None:
        """How long the platform's answer body asks to wait before trying again, when it says so there.

        A Retry-After header is read for every platform by `sending.py`.
        """
        ...

    def provider_says(self, response: httpx2.Response) -> str:
        """The platform's own words for refusing a message, read from its answer; may be empty."""
        ...


@dataclass(frozen=True)
class Sent:
    """The platform accepted the message."""


@dataclass(frozen=True)
class RetryableFailure:
    """The platform was unreachable, slow or busy: trying again later may work."""

    reason: str
    retry_after_seconds: int | None = None


@dataclass(frozen=True)
class PermanentFailure:
    """The platform refused the message, or would not be asked: trying again unchanged will not help."""

    reason: str


type SendResult = Sent | RetryableFailure | PermanentFailure


def read_fields(
    fields: Mapping[str, str], messages_if_missing: Mapping[str, str]
) -> dict[str, str]:
    """The expected fields, stripped of surrounding space.

    Raises:
        InvalidDestination: a field is missing or blank, or one is given that
            the platform does not use (reported under "fields", without its name).
    """
    errors = {
        name: message
        for name, message in messages_if_missing.items()
        if not fields.get(name, "").strip()
    }
    if set(fields) - set(messages_if_missing):
        errors["fields"] = "Holds a field this platform does not use."
    if errors:
        raise InvalidDestination(errors)
    return {name: fields[name].strip() for name in messages_if_missing}


def ending(secret: str) -> str:
    """The last four characters of a secret, for a hint."""
    return f"…{secret[-4:]}"
