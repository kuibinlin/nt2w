# ADR-0021: Alerts are checked inside NT2W and sent to administrators' destinations

- **Status:** Accepted
- **Date:** 2026-12-09
- **Decided by:** owner
- **Spec sections affected:** §17.8, §18.1

## Context

§17.8 asks for alerts on disk pressure, a stale scheduler, growing queues, failed backups and repeated provider errors, and recommends a Prometheus metrics endpoint with an optional Grafana profile. NT2W already delivers messages to Telegram, Google Chat and Slack (WI-016, WI-022), and the owner decided against an error-tracking service (no Sentry, 2026-12-09).

## Options considered

| Option | For | Against |
|---|---|---|
| **Health checks inside NT2W, sent to the administrators' own destinations and shown on the Admin jobs page** | No new container; reuses delivery, SSRF protection and encrypted credentials; works on a single host | NT2W cannot alert that NT2W itself is entirely down |
| Prometheus and Alertmanager containers behind a profile | Standard; alerts even when NT2W is down | Two more services, their configuration and their upgrades, for a small self-hosted instance |
| Admin page only | Simplest | Nobody is told until they look |

## Decision

A periodic health check runs in the scheduler process. It evaluates a fixed set of conditions (disk free below a threshold, scheduler heartbeat stale, a queue's oldest job too old, the last backup failed or too old, repeated failures of one stage or provider), each with thresholds as settings. A condition that becomes true raises an alert, recorded in PostgreSQL and sent once to every active destination of every active administrator; it is sent again only after it has cleared, or after a repeat interval (a setting). Open alerts are shown on the Admin jobs page. A Prometheus metrics endpoint (`prometheus-client`) is exposed for operators who run their own Prometheus, protected so that only administrators or a configured token can read it.

## Consequences

- No Alertmanager or Grafana container in the first release; an operator can scrape `/metrics` with their own.
- "NT2W is entirely down" is the operator's container health check and host monitoring to catch; the setup guide says so.
- Alert messages contain no transcript text, emails or secrets, only the condition, its value and a link to the Admin jobs page.

## How we will know it was wrong

An outage goes unnoticed because the process that should alert was itself the one down; then an external watchdog or Alertmanager profile is added.
