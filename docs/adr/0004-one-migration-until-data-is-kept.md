# ADR-0004: One migration revision, edited in place, until a deployment's data must be kept

- **Status:** Accepted
- **Date:** 2026-12-07
- **Decided by:** owner
- **Closes:** none
- **Spec sections affected:** none (§17.1 and §18.5 still apply from the first kept deployment)

## Context

The schema will change in almost every slice of milestones 1 to 4. No deployment holds data anyone needs: every database so far is a developer's or a test's. The project's migration rule ("never edit a merged migration; add a new one"; test each migration on a database that holds data) protects data that does not exist yet, at the cost of a long chain of small revisions that nobody will ever run one by one. The owner said during WI-001 that rebuilding the database is acceptable and that they do not want many revisions at this stage.

## Options considered

| Option | For | Against |
|---|---|---|
| One revision, `0001_initial`, edited in place; databases rebuilt (chosen) | One file shows the whole schema; no chain to maintain; matches the owner's wish | Every existing database must be rebuilt after a schema change; must be switched off before real data exists |
| A new revision per change, from the start | The usual discipline; nothing changes at the first release | Dozens of revisions before release, each tested against data that is thrown away |
| Squash the chain into one revision just before release | Ordinary workflow until then | Same churn now, and a risky squash later |

## Decision

Until the owner declares a deployment whose data must be kept, the schema lives in a single Alembic revision, `0001`, in `backend/migrations/versions/0001_initial.py`. A slice that changes the schema edits that revision, and `make db-reset` rebuilds the local database from it. The `migrate` job and the tests still run it from an empty database, so it is always proven to build the whole schema.

From the first kept deployment, `0001` is frozen and every later change is a new revision, under the full migration rule.

## Consequences

- `.claude/rules/migrations.md` carries the exception and when it ends.
- The test "upgrade from empty to head and back" stays; "upgrade a database that holds data" is not required while this ADR holds.
- A developer's database is rebuilt after pulling a schema change: `make db-reset` (it deletes the local data).
- The change of phase is a decision the owner records (a new ADR superseding this one, or a dated line here), not something an agent infers.

## How we will know it was wrong

Someone needs to keep data across a schema change before the owner has declared a kept deployment: then the freeze comes earlier.
