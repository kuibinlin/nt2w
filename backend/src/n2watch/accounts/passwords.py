"""Password hashes: Argon2id at the cost the settings give (spec section 17.2)."""

from functools import cached_property

from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from n2watch.core.settings import Settings


class PasswordHasher:
    """Hash passwords and check them, taking as long for an unknown user as for a known one.

    Both calls take tens of milliseconds of CPU on purpose: run them in a thread
    from async code.
    """

    def __init__(self, settings: Settings) -> None:
        self._argon2 = PasswordHash(
            (
                Argon2Hasher(
                    time_cost=settings.password_hash_time_cost,
                    memory_cost=settings.password_hash_memory_kib,
                    parallelism=settings.password_hash_parallelism,
                ),
            )
        )

    def hash(self, password: str) -> str:
        return self._argon2.hash(password)

    def verify(self, password: str, password_hash: str | None) -> bool:
        """Whether the password matches; with no hash (no such user), check a stand-in and say no."""
        if password_hash is None:
            self._argon2.verify(password, self._stand_in_hash)
            return False
        return self._argon2.verify(password, password_hash)

    @cached_property
    def _stand_in_hash(self) -> str:
        return self._argon2.hash("stand-in for an account that does not exist")
