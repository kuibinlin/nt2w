"""WI-008 C5: the delay before a retry doubles with each attempt, has jitter and a ceiling."""

import pytest

from n2watch.jobs.service import retry_delay_seconds


@pytest.mark.parametrize(
    ("attempt", "ceiling_seconds"), [(1, 60), (2, 120), (3, 240), (6, 1920), (7, 3600), (20, 3600)]
)
def test_the_delay_doubles_after_each_attempt_up_to_the_maximum(
    attempt: int, ceiling_seconds: int
) -> None:
    shortest = retry_delay_seconds(attempt, base_seconds=60, max_seconds=3600, jitter=0.0)
    longest = retry_delay_seconds(attempt, base_seconds=60, max_seconds=3600, jitter=0.999)

    assert shortest == ceiling_seconds / 2
    assert ceiling_seconds / 2 < longest < ceiling_seconds


def test_jitter_spreads_retries_that_failed_together() -> None:
    delays = {
        retry_delay_seconds(3, base_seconds=60, max_seconds=3600, jitter=jitter)
        for jitter in (0.1, 0.5, 0.9)
    }

    assert len(delays) == 3
