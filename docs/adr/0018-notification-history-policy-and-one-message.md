# ADR-0018: Tell users about new and first-sync videos, not historical ones, in one message each

- **Status:** Accepted under delegation, 2026-12-08; confirmed by the owner on 2026-12-11
- **Date:** 2026-12-08
- **Decided by:** the agent building WI-022, under the owner's delegation ("use your own judgement"); the owner confirms at hand-over
- **Closes:** OD-22
- **Spec sections affected:** §9 (FR-16), §10 (notification_deliveries), §17.7

## Context

FR-16 proposes that initial and manual historical syncs notify about newly eligible videos, with an option to suppress historical ones "to avoid flooding users"; §17.7 proposes "initial yes, historical no, configurable" (OD-22). It does not say how a video is known to be historical. A video is shared: it may be found by one user's manual check of last month and then be visible to every follower of the channel, and nothing records which run found it for whom. The same spec asks for "bounded message length and split/truncate predictably" (§17.7) and "keep messages concise or safely split if necessary" (FR-16), and the design brief asks that the chat message be calm and enough to decide (task T9).

## Options considered

| Option | For | Against |
|---|---|---|
| Classify by the sync run that found the video (link table video–run) | Exact about the trigger | A new link written by discovery (pipeline code owned elsewhere); a video found by several runs of several users has several answers; another user's backfill would decide for everyone |
| **Classify by publication time against each user's first sync window** | Uses data already kept (the initial run's frozen window, the video's publication); one answer per user and video, whoever's run found it; a backfill by one user never floods another | A manual check of past dates inside the first sync window counts as initial, not historical (it is the same three dates) |
| Split a long message into several | Nothing is cut | Several messages for one video (the opposite of calm); a partly sent message needs per-part state and can be duplicated in part |
| **One message, shortened to fit** | One video, one message; one send is one outcome, so retries stay simple; the full summary stays in NT2W (FR-16) | Very long summaries lose their last takeaways in chat |

## Decision

For each user, a video is **historical** when it was published before the start of that user's first sync window for the channel, **initial** when it was published inside that window, and **new** after it (a date-only publication is placed as discovery places it, ADR-0011). The kind is recorded on the delivery when it is created. New videos are always sent; initial ones unless `NT2W_NOTIFY_INITIAL_SYNC` is off (default on); historical ones only when `NT2W_NOTIFY_HISTORICAL` is on (default off). A delivery not sent because of the policy is recorded as skipped. A subscription with no initial run recorded counts every video as new.

Each delivery is one message, built to fit the platform's limit: overview and key takeaways, the takeaways dropped from the end and then the overview cut when it is too long, and never the title line or the links.

## Consequences

- No change to discovery: the policy reads the initial run's window and the video's publication.
- The settings are the operator's, for the whole instance; a per-user or per-request choice (§11's old `notify` flag) is not offered.
- A destination receives at most one message per video, so a crash can duplicate at most that one message (FR-08: at least once).
- Spec §17.7 and §10 updated; OD-22 closed.

## How we will know it was wrong

Users ask to be told about the past dates they asked for, or a platform's limit turns out smaller than the message often needs: then a per-request switch, or splitting, is reconsidered.
