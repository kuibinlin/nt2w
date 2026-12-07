"""Password hashes: Argon2id at the cost the settings give (spec section 17.2)."""

import asyncio

from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from n2watch.core.settings import Settings


class PasswordHasher:
    """Hash passwords and check them, taking as long for an unknown user as for a known one.

    Each hash or check takes tens of milliseconds of CPU and the configured
    memory on purpose. It runs in a thread, and at most
    `password_hash_concurrency` run at once, so that a burst of sign-ins cannot
    exhaust the container's memory.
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
        self._stand_in_hash = self._argon2.hash("stand-in for an account that does not exist")
        self._running = asyncio.Semaphore(settings.password_hash_concurrency)

    async def hash(self, password: str) -> str:
        async with self._running:
            return await asyncio.to_thread(self._argon2.hash, password)

    async def verify(self, password: str, password_hash: str | None) -> tuple[bool, str | None]:
        """Whether the password matches, and a new hash if the stored one has an older cost.

        With no hash (no such user) a stand-in is checked and the answer is no.
        """
        async with self._running:
            if password_hash is None:
                await asyncio.to_thread(self._argon2.verify, password, self._stand_in_hash)
                return False, None
            return await asyncio.to_thread(self._argon2.verify_and_update, password, password_hash)
