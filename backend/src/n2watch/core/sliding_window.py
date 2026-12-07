"""Sign-in attempts per username, so that guessing a password is slow (spec section 17.2).

An attempt counts from the moment it is admitted, before its password is
checked, so that many attempts sent at once cannot all slip in while the first
are still being checked. A successful sign-in forgets the username's attempts.

Kept in this process's memory: the API runs one process, and a restart that
forgets recent attempts is acceptable. Unknown usernames are counted the same
way as real ones, so that the limit does not reveal which exist.

The same sliding window also limits requests for an account, all under one key
(main.py, WI-010).
"""

import math
import time
from collections import deque
from collections.abc import Callable
from datetime import timedelta


class LoginAttempts:
    def __init__(
        self, limit: int, window: timedelta, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._limit = limit
        self._window_seconds = window.total_seconds()
        self._clock = clock
        self._attempts: dict[str, deque[float]] = {}

    def admit(self, username: str) -> int:
        """Count an attempt for this username and return 0, or return the seconds until it may try."""
        self._forget_old_attempts()
        attempts = self._attempts.setdefault(username, deque())
        if len(attempts) >= self._limit:
            oldest_counted = attempts[-self._limit]
            return math.ceil(oldest_counted + self._window_seconds - self._clock())
        attempts.append(self._clock())
        return 0

    def forget(self, username: str) -> None:
        self._attempts.pop(username, None)

    def _forget_old_attempts(self) -> None:
        cutoff = self._clock() - self._window_seconds
        for username in list(self._attempts):
            attempts = self._attempts[username]
            while attempts and attempts[0] <= cutoff:
                attempts.popleft()
            if not attempts:
                del self._attempts[username]
