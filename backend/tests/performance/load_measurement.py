"""The load test on synthetic data (WI-030): seed, drive the pages' API with many users, time the queue.

Not a test pytest collects: `make load-test` runs it in a container of the
backend's image, on the network of a throwaway stack (scripts/load-test.sh),
as `python -m tests.performance.load_measurement`. It needs that stack's empty,
migrated database in NT2W_DATABASE_URL and reaches the frontend at
http://frontend:3000, the ingress a browser uses.

1. Seeds the synthetic library of `load_library` and waits until the
   dispatcher has published the events of the jobs it left waiting.
2. Signs in every account through the API.
3. At each concurrency level, runs that many clients for a fixed time, each
   signed in as its own account, looping without pause over search, the
   feed, the videos list and a transcript, with isolation probes in between.
   Every answer is checked against the access rule: any video from a channel
   the account does not follow with an enabled subscription fails the run.
   An unexpected status (a search past its time limit, say) is counted and
   reported with the level, as a measurement.
4. Checks that no job was claimed, so that nothing could have asked YouTube
   for anything.
5. Writes a burst of no-op jobs, as `enqueue_job` writes them, and times each
   from the write to `succeeded`.

It prints the numbers as Markdown tables and exits non-zero if a check failed.
"""

import asyncio
import itertools
import math
import random
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx2
import psycopg
from sqlalchemy.engine import make_url

from nt2w.accounts.passwords import PasswordHasher
from nt2w.core.settings import Settings
from tests.performance.load_library import (
    LONG_PHRASE,
    PASSWORD,
    Library,
    seed_library,
)
from tests.performance.search_query_plans import RARE_ENGLISH, RARE_MANDARIN

FRONTEND_URL = "http://frontend:3000"
CONCURRENCY_LEVELS = (10, 50, 100)
SECONDS_PER_LEVEL = 60
PAGE_SIZE = 20
"""As the pages ask (frontend/src/features/library/library-api.ts and features/search/search-api.ts)."""
REQUEST_TIMEOUT_SECONDS = 60
QUEUE_BURST_JOBS = 5_000
"""One per subscription: what a check of everyone's channels at the shared default time could queue."""
QUEUE_DEADLINE_SECONDS = 600
OUTBOX_DEADLINE_SECONDS = 300

SEARCHES = (
    ("a", "1 character, English"),
    ("的", "1 character, Mandarin"),
    ("zq", "2 characters, rare"),
    ("政府", "2 characters, Mandarin"),
    ("the", "3 characters, in nearly every video"),
    ("which", "5 characters, common word"),
    (RARE_MANDARIN, "5 characters, Mandarin, rare"),
    (RARE_ENGLISH, "14 characters, rare"),
    (LONG_PHRASE, "57 characters, rare"),
)
MARKER_SEARCH = "8 characters, a channel's marker (titles)"


@dataclass
class Measurements:
    """Latencies and errors per operation, and what the isolation checks found."""

    latencies_ms: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    errors: Counter[str] = field(default_factory=Counter)
    """Answers other than the one expected, by operation and status: measured, not a failure."""
    requests: int = 0
    videos_checked: int = 0
    probes: int = 0
    violations: list[str] = field(default_factory=list)
    """Anything shown that the access rule forbids, or hidden that it allows: fails the run."""


class LoadClient:
    """One signed-in account making requests, checking each answer against what it may see."""

    def __init__(self, username: str, library: Library, measurements: Measurements) -> None:
        self.username = username
        self.visible = library.visible_channels[username]
        self.library = library
        self.measurements = measurements
        self.http = httpx2.AsyncClient(
            base_url=f"{FRONTEND_URL}/api", timeout=REQUEST_TIMEOUT_SECONDS
        )
        self.randomness = random.Random(username)

    async def sign_in(self) -> None:
        response = await self.http.post(
            "/auth/login", json={"username": self.username, "password": PASSWORD}
        )
        if response.status_code != 204:
            raise RuntimeError(f"{self.username} could not sign in: {response.status_code}")

    async def run_until(self, deadline: float) -> None:
        steps = itertools.cycle(
            (self.search, self.read_feed, self.read_videos, self.search, self.probe)
        )
        while time.monotonic() < deadline:
            await next(steps)()

    async def search(self) -> None:
        query, label = self.randomness.choice(SEARCHES)
        body = await self._get_videos(f"search: {label}", "/search", {"q": query}, "videos")
        if body and body["videos"]:
            first = body["videos"][0]["youtube_video_id"]
            await self._get("transcript of a result", f"/videos/{first}/transcript", {}, 200)

    async def read_feed(self) -> None:
        body = await self._get_videos("feed, first page", "/feed", {}, "items")
        if body and body["next_cursor"] is not None:
            await self._get_videos(
                "feed, page 2", "/feed", {"cursor": body["next_cursor"]}, "items"
            )

    async def read_videos(self) -> None:
        body = await self._get_videos("videos, first page", "/videos", {}, "items")
        for _ in range(2):
            if not body or body["next_cursor"] is None:
                return
            body = await self._get_videos(
                "videos, pages 2 and 3", "/videos", {"cursor": body["next_cursor"]}, "items"
            )

    async def probe(self) -> None:
        """Ask for a channel this user may not see, and for one of its own.

        The hidden channel is one the user never followed or, half the time
        when the user has paused any, one whose subscription is paused.
        """
        self.measurements.probes += 1
        paused = self.library.paused_channels[self.username]
        never_followed = set(self.library.all_channels) - self.visible - paused
        hidden = paused if paused and self.randomness.random() < 0.5 else never_followed
        hidden_channel = self.randomness.choice(sorted(hidden))
        hidden_video = self.library.a_video_of[hidden_channel]
        await self._get("probe: another channel's video", f"/videos/{hidden_video}", {}, 404)
        body = await self._get_videos(
            f"search: {MARKER_SEARCH}",
            "/search",
            {"q": self.library.marker_of[hidden_channel]},
            "videos",
        )
        if body and body["videos"]:
            self.measurements.violations.append(f"{self.username} found {hidden_channel}'s marker")

        own_channel = self.randomness.choice(sorted(self.visible))
        body = await self._get_videos(
            f"search: {MARKER_SEARCH}",
            "/search",
            {"q": self.library.marker_of[own_channel]},
            "videos",
        )
        if body and not body["videos"]:
            self.measurements.violations.append(
                f"{self.username} did not find their own {own_channel}"
            )

    async def _get_videos(
        self, label: str, path: str, parameters: dict[str, str], list_name: str
    ) -> dict[str, Any] | None:
        """GET a list of videos and check that each is from a channel this account may see."""
        body = await self._get(label, path, {**parameters, "limit": str(PAGE_SIZE)}, 200)
        if body is None:
            return None
        for video in body[list_name]:
            self.measurements.videos_checked += 1
            channel = video["channel"]["youtube_channel_id"]
            if channel not in self.visible:
                self.measurements.violations.append(
                    f"{self.username} was shown a video of {channel} ({label})"
                )
        return body

    async def _get(
        self, label: str, path: str, parameters: dict[str, str], expected_status: int
    ) -> dict[str, Any] | None:
        started = time.perf_counter()
        try:
            response = await self.http.get(path, params=parameters)
        except httpx2.HTTPError as error:
            self.measurements.errors[f"{label}: {type(error).__name__}"] += 1
            return None
        self.measurements.latencies_ms[label].append((time.perf_counter() - started) * 1000)
        self.measurements.requests += 1
        if response.status_code != expected_status:
            if response.status_code == 200:  # a 404 was expected: something hidden was shown
                self.measurements.violations.append(f"{self.username} was shown {path}")
            self.measurements.errors[f"{label}: {response.status_code}"] += 1
            return None
        body: dict[str, Any] = response.json()
        return body


def main() -> None:
    settings = Settings()
    database_url = (
        make_url(settings.database_url.get_secret_value())
        .set(drivername="postgresql")
        .render_as_string(hide_password=False)
    )
    print(f"# NT2W load test on synthetic data, {datetime.now(UTC):%Y-%m-%d %H:%M} UTC\n")
    with psycopg.connect(database_url) as connection:
        library, seeded_at = seed(connection, settings)
        wait_for_the_outbox(connection)
    failures = asyncio.run(measure_requests(library))
    with psycopg.connect(database_url, autocommit=True) as connection:
        failures += jobs_claimed_since(connection, seeded_at)
        measure_queue(connection)
    if failures:
        print("\n## FAILED\n")
        print("\n".join(f"- {failure}" for failure in failures))
        sys.exit(1)
    print("\nEvery check passed.")


def seed(connection: psycopg.Connection[Any], settings: Settings) -> tuple[Library, datetime]:
    started = time.monotonic()
    password_hash = asyncio.run(PasswordHasher(settings).hash(PASSWORD))
    seeded_at = datetime.now(UTC)
    library = seed_library(connection, password_hash, seeded_at)
    connection.autocommit = True
    # Give the planner the statistics a database in use would already have.
    connection.execute("VACUUM ANALYZE")
    seconds = time.monotonic() - started
    counts = connection.execute(
        """
        SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM subscriptions),
               (SELECT count(*) FROM subscriptions WHERE NOT enabled),
               (SELECT count(DISTINCT channel_id) FROM subscriptions), (SELECT count(*) FROM videos),
               (SELECT count(*) FROM videos WHERE transcript_status = 'complete'),
               (SELECT count(*) FROM summaries), (SELECT count(*) FROM transcript_segments),
               (SELECT count(*) FROM processing_jobs),
               pg_size_pretty(pg_database_size(current_database()))
        """
    ).fetchone()
    assert counts is not None
    print("## The synthetic library\n")
    print(
        _table(
            ["Accounts", "Subscriptions", "Paused", "Channels followed", "Videos"]
            + ["Transcribed", "Summaries", "Segments", "Jobs", "Database"],
            [[str(value) for value in counts]],
        )
    )
    print(f"\nSeeded and analysed in {seconds:.0f} s.\n")
    return library, seeded_at


def wait_for_the_outbox(connection: psycopg.Connection[Any]) -> None:
    """Wait until the dispatcher has published every due event, so that it is idle when measured."""
    deadline = time.monotonic() + OUTBOX_DEADLINE_SECONDS
    while time.monotonic() < deadline:
        row = connection.execute(
            "SELECT count(*) FROM outbox_events WHERE published_at IS NULL AND available_at <= now()"
        ).fetchone()
        if row is not None and row[0] == 0:
            return
        time.sleep(1)
    raise RuntimeError("The dispatcher did not publish the seeded events in time")


async def measure_requests(library: Library) -> list[str]:
    measurements = Measurements()
    clients = [LoadClient(username, library, measurements) for username in library.usernames]
    try:
        for client in clients:  # one at a time: password hashing is slow by design
            await client.sign_in()
        print("## Requests\n")
        print(
            f"Closed loop through the frontend's ingress, no pause between requests, "
            f"{SECONDS_PER_LEVEL} s per level, pages of {PAGE_SIZE}. Milliseconds.\n"
        )
        for level in CONCURRENCY_LEVELS:
            measurements.latencies_ms.clear()
            measurements.errors.clear()
            measurements.requests = 0
            started = time.monotonic()
            deadline = started + SECONDS_PER_LEVEL
            await asyncio.gather(*(client.run_until(deadline) for client in clients[:level]))
            elapsed = time.monotonic() - started
            print(
                f"### {level} concurrent clients: {measurements.requests} requests "
                f"in {elapsed:.0f} s, {measurements.requests / elapsed:.1f} a second\n"
            )
            print(_latency_table(measurements.latencies_ms))
            print()
            if measurements.errors:
                print("Answered with an error (the time limit of search is 503; 500 is the API's")
                print("wait for a database connection running out):\n")
                errors = sorted(measurements.errors.items())
                print(_table(["Operation: status", "Count"], [[k, str(v)] for k, v in errors]))
                print()
    finally:
        for client in clients:
            await client.http.aclose()
    print(
        f"Isolation: {measurements.videos_checked} videos in answers checked against the "
        f"subscriptions, {measurements.probes} probes, "
        f"{len(measurements.violations)} violations.\n"
    )
    return measurements.violations[:50]


def measure_queue(connection: psycopg.Connection[Any]) -> None:
    """Write a burst of no-op jobs in one transaction, as `enqueue_job` would, and time each."""
    with connection.transaction():
        connection.execute(
            """
            WITH jobs AS (
              INSERT INTO processing_jobs (id, job_key, stage, status, attempts, fencing_token)
              SELECT gen_random_uuid(), 'load-burst:' || n, 'noop', 'queued', 0, 0
              FROM generate_series(1, %s) AS n
              RETURNING id
            )
            INSERT INTO outbox_events (job_id) SELECT id FROM jobs
            """,
            (QUEUE_BURST_JOBS,),
        )
    started = time.monotonic()
    while time.monotonic() - started < QUEUE_DEADLINE_SECONDS:
        row = connection.execute(
            "SELECT count(*) FROM processing_jobs WHERE job_key LIKE 'load-burst:%' "
            "AND status <> 'succeeded'"
        ).fetchone()
        if row is not None and row[0] == 0:
            break
        time.sleep(0.5)
    rows = connection.execute(
        """
        SELECT extract(epoch FROM o.published_at - j.created_at) * 1000,
               extract(epoch FROM j.finished_at - o.published_at) * 1000,
               extract(epoch FROM j.finished_at - j.created_at) * 1000, j.status, j.attempts
        FROM processing_jobs j JOIN outbox_events o ON o.job_id = j.id
        WHERE j.job_key LIKE 'load-burst:%'
        """
    ).fetchall()
    succeeded = [row for row in rows if row[3] == "succeeded"]
    print(f"## Queue: a burst of {QUEUE_BURST_JOBS} no-op jobs\n")
    print(
        f"{len(succeeded)} of {len(rows)} succeeded; "
        f"{sum(1 for row in rows if row[4] > 1)} needed more than one attempt.\n"
    )
    print(
        _latency_table(
            {
                "written to published (the dispatcher)": [float(row[0]) for row in succeeded],
                "published to succeeded (the worker)": [float(row[1]) for row in succeeded],
                "written to succeeded": [float(row[2]) for row in succeeded],
            }
        )
    )


def jobs_claimed_since(connection: psycopg.Connection[Any], seeded_at: datetime) -> list[str]:
    """Any job but the burst's that a worker claimed: it might have asked YouTube for something."""
    row = connection.execute(
        "SELECT count(*) FROM processing_jobs WHERE stage <> 'noop' AND claimed_at >= %s",
        (seeded_at,),
    ).fetchone()
    claimed = 0 if row is None else row[0]
    return [f"{claimed} jobs other than no-op jobs were claimed"] if claimed else []


def percentile(values: Sequence[float], fraction: float) -> float:
    """The nearest-rank percentile of `values`, which must not be empty."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def _latency_table(latencies_ms: dict[str, list[float]]) -> str:
    rows = [
        [label, str(len(values))]
        + [f"{percentile(values, fraction):.0f}" for fraction in (0.5, 0.95, 0.99, 1.0)]
        for label, values in sorted(latencies_ms.items())
        if values
    ]
    return _table(["Operation", "Count", "p50", "p95", "p99", "Max"], rows)


def _table(headings: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headings) + " |", "|" + "---|" * len(headings)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


if __name__ == "__main__":
    main()
