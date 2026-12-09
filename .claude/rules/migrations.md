---
paths:
  - "**/migrations/**"
  - "**/alembic.ini"
---

# Database migrations (Alembic)

Spec: sections 10, 17.1 and 18.5.

- **Until a deployment's data must be kept (ADR-0004):** the whole schema is one revision, `backend/migrations/versions/0001_initial.py`. Edit it in place; rebuild the local database with `make db-reset`; do not add a second revision. The rest of this file applies, except testing on a database that holds data. When the owner declares a kept deployment, `0001` is frozen and the rule below takes over.
- Every schema change is a migration in version control. Never change a database by hand, and never edit a migration that has been merged; add a new one.
- A migration is reviewed as code: read the generated file and remove anything it guessed wrong. Autogenerate misses renames, check constraints, partial indexes and extensions such as `pg_trgm`.
- Migrations run once per release, as the one-shot job, before the application starts. Application code never creates or alters tables at start-up.
- Test each migration on a database that already holds data: upgrade from the previous revision, and check that existing rows survive.
- Ask the owner before any migration that drops a table or column, rewrites a large table, or changes the meaning of existing data. Say what is lost and how it would be restored.
- Constraints carry the rules of the data model: unique canonical channel ID, unique YouTube video ID, unique user and channel pair, unique video and segment index, one active job per key (spec §10, §17.3).
- Enumerations are stored as text with a check constraint, so that adding a value is a simple migration.
- A partial unique index used by `INSERT … ON CONFLICT` must repeat its condition as literal SQL, not as bound parameters (learned in Dongle; keep the regression test).
