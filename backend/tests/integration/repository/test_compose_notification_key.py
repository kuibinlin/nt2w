"""WI-022 C9, WI-026 C15: only the services that need the notification key are given it (spec §17.7).

The API encrypts and tests destinations; the worker sends deliveries; the
scheduler sends alerts to administrators' destinations (ADR-0021). The
dispatcher, the transcription worker and the migration job never read a
credential, so a leak from one of them must not reveal the key. Docker Compose
resolves the file's anchors and variables as it would when the stack starts,
here with `.env.example`'s placeholder secrets and every other setting at its default.
"""

from tests.integration.compose_support import EVERY_PROFILE, resolved_services


def test_c9_only_the_api_the_worker_and_the_scheduler_get_the_notification_key() -> None:
    # Every service, those behind profiles too: the transcription worker, which
    # handles downloaded media, must never get the key.
    services = resolved_services(profiles=EVERY_PROFILE)

    holders = {
        name
        for name, service in services.items()
        if "NT2W_NOTIFICATION_KEY" in (service.get("environment") or {})
    }

    assert holders == {"api", "worker", "scheduler"}
