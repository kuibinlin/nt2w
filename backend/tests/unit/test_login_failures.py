"""WI-006 C8: failed sign-ins per username, within a sliding window."""

from datetime import timedelta

from n2watch.accounts.login_failures import LoginFailures


class FakeClock:
    def __init__(self) -> None:
        self.seconds = 1000.0

    def __call__(self) -> float:
        return self.seconds


def test_a_username_may_try_until_the_limit_then_waits_for_the_window() -> None:
    clock = FakeClock()
    failures = LoginFailures(limit=3, window=timedelta(minutes=15), clock=clock)

    for _ in range(2):
        failures.record("alice")
    assert failures.retry_after_seconds("alice") == 0

    failures.record("alice")
    assert failures.retry_after_seconds("alice") == 900

    clock.seconds += 899
    assert failures.retry_after_seconds("alice") == 1
    clock.seconds += 1
    assert failures.retry_after_seconds("alice") == 0


def test_only_failures_inside_the_window_count() -> None:
    clock = FakeClock()
    failures = LoginFailures(limit=2, window=timedelta(minutes=1), clock=clock)

    failures.record("alice")
    clock.seconds += 61
    failures.record("alice")

    assert failures.retry_after_seconds("alice") == 0


def test_usernames_are_counted_apart_and_success_clears_the_count() -> None:
    failures = LoginFailures(limit=1, window=timedelta(minutes=15), clock=FakeClock())

    failures.record("alice")
    assert failures.retry_after_seconds("bob") == 0
    assert failures.retry_after_seconds("alice") > 0

    failures.clear("alice")
    assert failures.retry_after_seconds("alice") == 0
