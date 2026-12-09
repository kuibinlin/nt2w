# ADR-0020: Quotas and rate limits are settings now; SLOs wait for the deployment host

- **Status:** Accepted
- **Date:** 2026-12-09
- **Decided by:** owner
- **Closes:** OD-24 in part (limits); the SLOs stay open with OD-01
- **Spec sections affected:** §11, §12, §16, §17.8

## Context

The specification asks for rate limits, backfill ceilings, per-user quotas and measurable SLOs, "set after benchmarking" (OD-24). The deployment host is not chosen (OD-01), so throughput and latency measured on a development Mac would promise numbers the real host may not meet. Limits that protect the instance from one user or one client are needed whatever the host.

## Options considered

| Option | For | Against |
|---|---|---|
| **Limits as typed settings with generous defaults; SLOs after a benchmark on the real host** | Protection now; the operator tunes each limit in `.env`; no number promised without evidence | SLOs remain open for the first release |
| Set SLOs from measurements on the development Mac | A complete answer now | The numbers describe the wrong machine; they would be rewritten at the first deployment |

## Decision

Each quota and rate limit is a typed, validated setting with a default, listed in `.env.example`: channels followed per user, manual syncs per user per hour and the longest window one run covers (both existing, WI-019), and per-client request limits on sign-in, registration and search. A request over a limit gets `429` with a problem-details body and a `Retry-After` header. Numeric SLOs are not set; the load test on synthetic data measures this instance, and SLOs are written from a benchmark on the chosen host (OD-01).

## Consequences

- OD-24 keeps one open part: the SLOs, needed with OD-01.
- Per-client limits are counted in Redis, which is allowed to lose them: a restart forgets the counters, which errs towards letting requests through, never towards losing data.

## How we will know it was wrong

A limit's default blocks ordinary use (users report `429`s), or an instance is overwhelmed with every limit at its default.
