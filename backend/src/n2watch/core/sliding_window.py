"""A limit on how often something may happen per key, within a sliding window.

Used for sign-in attempts per username (spec section 17.2, WI-006), requests
for an account under one key (WI-010) and test messages per user (WI-016).

An attempt counts from the moment it is admitted, before the work it guards is
done, so that many attempts sent at once cannot all slip in while the first are
still running. Kept in this process's memory: the API runs one process, and a
restart that forgets recent attempts is acceptable.
"""

import math
import time
from collections import deque
from collections.abc import Callable
from datetime import timedelta


class SlidingWindowLimit:
    def __init__(
        self, limit: int, window: timedelta, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._limit = limit
        self._window_seconds = window.total_seconds()
        self._clock = clock
        self._attempts: dict[str, deque[float]] = {}

    def admit(self, key: str) -> int:
        """Count an attempt for this key and return 0, or return the seconds until it may try."""
        self._forget_old_attempts()
        attempts = self._attempts.setdefault(key, deque())
        if len(attempts) >= self._limit:
            oldest_counted = attempts[-self._limit]
            return math.ceil(oldest_counted + self._window_seconds - self._clock())
        attempts.append(self._clock())
        return 0

    def forget(self, key: str) -> None:
        self._attempts.pop(key, None)

    def _forget_old_attempts(self) -> None:
        cutoff = self._clock() - self._window_seconds
        for key in list(self._attempts):
            attempts = self._attempts[key]
            while attempts and attempts[0] <= cutoff:
                attempts.popleft()
            if not attempts:
                del self._attempts[key]
