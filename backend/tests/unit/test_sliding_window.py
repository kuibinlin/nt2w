"""WI-006 C8, WI-016 C6: attempts per key (a username, a user), within a sliding window."""

from datetime import timedelta

from n2watch.core.sliding_window import SlidingWindowLimit


class FakeClock:
    def __init__(self) -> None:
        self.seconds = 1000.0

    def __call__(self) -> float:
        return self.seconds


def test_a_username_is_admitted_up_to_the_limit_then_waits_for_the_window() -> None:
    clock = FakeClock()
    attempts = SlidingWindowLimit(limit=3, window=timedelta(minutes=15), clock=clock)

    assert [attempts.admit("alice") for _ in range(3)] == [0, 0, 0]
    assert attempts.admit("alice") == 900

    clock.seconds += 899
    assert attempts.admit("alice") == 1
    clock.seconds += 1
    assert attempts.admit("alice") == 0


def test_attempts_still_being_checked_count_against_the_limit() -> None:
    # Many attempts sent at once are all admitted before any password check
    # ends; only the first `limit` of them may go ahead.
    attempts = SlidingWindowLimit(limit=2, window=timedelta(minutes=15), clock=FakeClock())

    admitted = [attempts.admit("root") == 0 for _ in range(50)]

    assert admitted.count(True) == 2


def test_only_attempts_inside_the_window_count() -> None:
    clock = FakeClock()
    attempts = SlidingWindowLimit(limit=2, window=timedelta(minutes=1), clock=clock)

    attempts.admit("alice")
    clock.seconds += 61
    attempts.admit("alice")

    assert attempts.admit("alice") == 0


def test_usernames_are_counted_apart_and_forgetting_clears_the_count() -> None:
    attempts = SlidingWindowLimit(limit=1, window=timedelta(minutes=15), clock=FakeClock())

    attempts.admit("alice")
    assert attempts.admit("bob") == 0
    assert attempts.admit("alice") > 0

    attempts.forget("alice")
    assert attempts.admit("alice") == 0
