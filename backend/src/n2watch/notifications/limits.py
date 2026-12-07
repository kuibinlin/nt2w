"""Test messages per user per hour, so that a destination cannot be used to flood a chat (WI-016).

Kept in this process's memory, as sign-in attempts are (accounts/login_attempts.py):
the API runs one process, and a restart that forgets recent tests is acceptable.
"""

import math
import time
import uuid
from collections import deque
from collections.abc import Callable

WINDOW_SECONDS = 60 * 60


class HourlyTestMessageLimit:
    def __init__(self, limit: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._limit = limit
        self._clock = clock
        self._sent: dict[uuid.UUID, deque[float]] = {}

    def admit(self, user_id: uuid.UUID) -> int:
        """Count a test for this user and return 0, or return the seconds until they may test again."""
        now = self._clock()
        sent = self._sent.setdefault(user_id, deque())
        while sent and sent[0] <= now - WINDOW_SECONDS:
            sent.popleft()
        if len(sent) >= self._limit:
            return max(1, math.ceil(sent[0] + WINDOW_SECONDS - now))
        sent.append(now)
        return 0
