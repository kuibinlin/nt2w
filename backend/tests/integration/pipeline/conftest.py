"""The transcription stage's tests use the queue tests' database, sessions and settings."""

from tests.integration.jobs.conftest import job_settings, sessions

__all__ = ["job_settings", "sessions"]
