"""The overview in the Prometheus text format, for an operator's own Prometheus (spec §17.8, ADR-0021).

A registry is built for each scrape from the overview, which is read from
PostgreSQL: the API keeps no counters of its own, so every API process
answers alike and a restart loses nothing.
"""

from prometheus_client import CollectorRegistry, Gauge, generate_latest

from nt2w.operations.conditions import CONDITIONS
from nt2w.operations.overview import JobsOverview


def metrics_text(overview: JobsOverview) -> bytes:
    """The overview's numbers as gauges; never an error message, a name or an address."""
    registry = CollectorRegistry()
    waiting = Gauge(
        "nt2w_jobs_waiting", "Jobs queued or waiting to retry.", ["stage"], registry=registry
    )
    running = Gauge("nt2w_jobs_running", "Jobs running now.", ["stage"], registry=registry)
    oldest_due = Gauge(
        "nt2w_job_oldest_due_seconds",
        "How long the oldest job that may start has waited to start; 0 when none may.",
        ["stage"],
        registry=registry,
    )
    for queue in overview.queues:
        waiting.labels(queue.stage).set(queue.waiting)
        running.labels(queue.stage).set(queue.running)
        oldest_due.labels(queue.stage).set(queue.oldest_due_seconds or 0)

    finished = Gauge(
        f"nt2w_jobs_finished_{overview.window_hours}h",
        f"Jobs that finished in the last {overview.window_hours} hours, by outcome.",
        ["stage", "outcome"],
        registry=registry,
    )
    retried = Gauge(
        f"nt2w_jobs_retried_{overview.window_hours}h",
        f"Jobs that finished in the last {overview.window_hours} hours after more than one attempt.",
        ["stage"],
        registry=registry,
    )
    for outcome in overview.outcomes:
        finished.labels(outcome.stage, "succeeded").set(outcome.succeeded)
        finished.labels(outcome.stage, "failed").set(outcome.failed)
        retried.labels(outcome.stage).set(outcome.retried)

    heartbeat_age = Gauge(
        "nt2w_scheduler_heartbeat_age_seconds",
        "Seconds since the scheduler last finished a tick; +Inf if it never has.",
        registry=registry,
    )
    heartbeat_age.set(
        float("inf") if overview.scheduler.age_seconds is None else overview.scheduler.age_seconds
    )

    alerts_open = Gauge(
        "nt2w_alerts_open", "Open alerts, by condition.", ["condition"], registry=registry
    )
    for condition in CONDITIONS:
        alerts_open.labels(condition).set(
            sum(1 for alert in overview.alerts if alert.condition == condition)
        )
    return generate_latest(registry)
