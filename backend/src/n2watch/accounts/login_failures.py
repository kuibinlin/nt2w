"""Failed sign-ins per username, so that guessing a password is slow (spec section 17.2).

Kept in this process's memory: the API runs one process, and a restart that
forgets recent failures is acceptable. Unknown usernames are counted the same
way as real ones, so that the limit does not reveal which exist.
"""

import math
import time
from collections import deque
from collections.abc import Callable
from datetime import timedelta


class LoginFailures:
    def __init__(
        self, limit: int, window: timedelta, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._limit = limit
        self._window_seconds = window.total_seconds()
        self._clock = clock
        self._failures: dict[str, deque[float]] = {}

    def retry_after_seconds(self, username: str) -> int:
        """Seconds until this username may try again; 0 when it may try now."""
        self._forget_old_failures()
        failures = self._failures.get(username, deque())
        if len(failures) < self._limit:
            return 0
        oldest_counted = failures[-self._limit]
        return math.ceil(oldest_counted + self._window_seconds - self._clock())

    def record(self, username: str) -> None:
        self._forget_old_failures()
        self._failures.setdefault(username, deque()).append(self._clock())

    def clear(self, username: str) -> None:
        self._failures.pop(username, None)

    def _forget_old_failures(self) -> None:
        cutoff = self._clock() - self._window_seconds
        for username in list(self._failures):
            failures = self._failures[username]
            while failures and failures[0] <= cutoff:
                failures.popleft()
            if not failures:
                del self._failures[username]
