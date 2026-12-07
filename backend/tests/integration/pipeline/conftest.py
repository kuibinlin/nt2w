"""The pipeline's tests use the queue tests' database, sessions, settings and stream prefix."""

from tests.integration.jobs.conftest import job_settings, sessions, stream_prefix

__all__ = ["job_settings", "sessions", "stream_prefix"]
