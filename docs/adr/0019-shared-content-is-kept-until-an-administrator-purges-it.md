# ADR-0019: Shared content is kept until an administrator purges it

- **Status:** Accepted
- **Date:** 2026-12-09
- **Decided by:** owner
- **Closes:** OD-23
- **Spec sections affected:** §3 (FR-02), §16, §17.8

## Context

Channels, videos, transcripts and summaries are shared and processed once (FR-02). When the last subscriber of a channel unsubscribes, nothing references that content any more, but it cost a download, a transcription and a summary to make, and a user may follow the channel again tomorrow. §17.8 says "configure retention explicitly; never silently delete shared content still used by others". The specification left the policy open (OD-23).

## Options considered

| Option | For | Against |
|---|---|---|
| **Keep; an administrator lists and purges unreferenced content** | Nothing disappears by surprise; a re-subscription finds its history at no cost; one explicit, audited action | Disk use grows until someone acts |
| Delete automatically after a grace period (a setting) | Bounded disk use without anyone acting | A scheduled delete of shared content is the riskiest code in the product; a user returning after the grace period pays for reprocessing |
| Keep forever | No code | No way to reclaim space short of SQL |

## Decision

Shared content is never deleted automatically. A channel no active subscription references is **unreferenced**. The Admin pages list unreferenced channels with their video count and the last time anyone followed them, and an administrator can purge one: its videos, transcripts, summaries, jobs and deliveries go with it, in one transaction that first re-checks, inside the same query, that no subscription references the channel. The purge is an audit event.

## Consequences

- No scheduled sweep of shared content; disk pressure is reported by the operations alerts (ADR-0021), and the administrator decides.
- A subscription (active or paused) keeps its channel referenced; only a channel with no subscription rows at all can be purged.
- The purge must be safe against a subscription created at the same moment: the re-check and the delete run in one transaction under a row lock on the channel.

## How we will know it was wrong

Instances run out of disk because no one purges, or administrators ask for the same purge on a timer: then a grace-period sweep, off by default, is added by a new ADR.
