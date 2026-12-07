---
paths:
  - "infra/**"
  - "compose.yaml"
  - "compose.*.yaml"
  - "**/Dockerfile"
  - ".github/**"
  - ".env.example"
  - "Makefile"
  - "scripts/**"
  - ".githooks/**"
  - ".pre-commit-config.yaml"
---

# Containers, Compose, CI, hooks and configuration

Spec: sections 17.1, 17.8, 18 and 18.5.

- **Only the ingress is published.** PostgreSQL, Redis, the API, Ollama and any inference endpoint stay on the private network. A port opened for development binds to 127.0.0.1.
- **Pinned, never floating.** Image tags and digests, tool versions and model revisions are exact. No `latest`, no prereleases. A version changes through the `dependency` skill, which also updates `docs/dependency-baseline.md`.
- **Containers run as a non-root user**, have health checks, restart policies and resource limits, and stop gracefully.
- **Secrets are never in the repository**, an image layer or a Compose file. `.env.example` lists names and safe defaults only.
- **Migrations are a one-shot job** that the application services wait for; no service migrates on start-up.
- **Redis is a durable broker here:** AOF on, `noeviction`, its own volume, credentials, no cache workload on the same instance (spec §18.3).
- **Model caches and database data live on named volumes.** The media work area is temporary and is not a library.
- **GPU is optional.** Do not assume NVIDIA support; on macOS the transcription worker runs natively (spec §19.10).
- **CI runs what a developer runs:** frozen installs, format, lint, types, unit and integration tests with real PostgreSQL and Redis, migrations from empty, container builds. CI never contacts YouTube, a chat platform or a model download.
- Use `docker compose` (v2). Adding a service or a container is an architecture change: it needs an ADR.
