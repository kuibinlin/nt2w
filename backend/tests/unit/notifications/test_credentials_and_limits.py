"""WI-016 C2 and C6: credentials are unreadable without their key, and tests are limited per user."""

import uuid
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from n2watch.core.sliding_window import SlidingWindowLimit
from n2watch.notifications.credentials import CredentialCipher, UnreadableCredentials

HOUR_SECONDS = 60 * 60
CREDENTIALS = {"webhook_url": "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghij"}


def new_cipher() -> CredentialCipher:
    return CredentialCipher(SecretStr(Fernet.generate_key().decode()))


def test_c2_credentials_come_back_only_with_the_key_they_were_encrypted_with() -> None:
    cipher = new_cipher()

    encrypted = cipher.encrypt(CREDENTIALS)

    assert "hooks.slack.com" not in encrypted
    assert "abcdefghij" not in encrypted
    assert cipher.decrypt(encrypted) == CREDENTIALS
    with pytest.raises(UnreadableCredentials):
        new_cipher().decrypt(encrypted)


def test_c2_credentials_changed_in_the_database_are_refused_not_decrypted() -> None:
    cipher = new_cipher()
    encrypted = cipher.encrypt(CREDENTIALS)
    changed = encrypted[:-5] + ("A" if encrypted[-5] != "A" else "B") + encrypted[-4:]

    with pytest.raises(UnreadableCredentials):
        cipher.decrypt(changed)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_c6_past_the_limit_a_user_waits_until_their_oldest_test_is_an_hour_old() -> None:
    clock = Clock()
    limit = SlidingWindowLimit(3, timedelta(hours=1), clock)
    user, other_user = str(uuid.uuid4()), str(uuid.uuid4())

    for minute in range(3):
        clock.now = 1000.0 + minute * 60
        assert limit.admit(user) == 0
    assert limit.admit(user) == HOUR_SECONDS - 2 * 60
    assert limit.admit(other_user) == 0

    clock.now = 1000.0 + HOUR_SECONDS
    assert limit.admit(user) == 0
    assert limit.admit(user) > 0
