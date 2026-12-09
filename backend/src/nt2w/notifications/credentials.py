"""Destination credentials encrypted at rest (FR-01, spec §17.7).

Fernet (AES-128 in CBC mode with an HMAC-SHA256, from `cryptography`, spec
§18.1) with a key from the settings, kept apart from the database: a copy of
the database alone does not reveal a token or a webhook URL, and a changed
ciphertext is detected rather than decrypted.
"""

import json
from collections.abc import Mapping

from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr


class UnreadableCredentials(Exception):
    """Stored credentials could not be decrypted: another key, or changed in the database."""


class CredentialCipher:
    def __init__(self, key: SecretStr) -> None:
        self._fernet = Fernet(key.get_secret_value())

    def encrypt(self, credentials: Mapping[str, str]) -> str:
        return self._fernet.encrypt(json.dumps(dict(credentials)).encode()).decode()

    def decrypt(self, encrypted: str) -> dict[str, str]:
        """Raises UnreadableCredentials: not encrypted with this key, or changed since."""
        try:
            plain = self._fernet.decrypt(encrypted)
        except InvalidToken:
            raise UnreadableCredentials from None
        credentials: dict[str, str] = json.loads(plain)
        return credentials
