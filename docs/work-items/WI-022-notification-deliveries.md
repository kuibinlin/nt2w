# WI-022: Each follower gets one message per new summarised video on each of their destinations, and the message is enough to decide

- **Status:** Done
- **Milestone:** M5 (roadmap M5, slices 2 and 3)
- **Requirements:** FR-16 (delivery rules), FR-08 (idempotency and recovery for deliveries), FR-02 (shared content, private destinations), FR-15 (adapters, retry guidance)
- **Spec sections:** §5 (FR-08), §9 (FR-15, FR-16), §10 (notification_deliveries), §11, §12, §13 (AC-19, AC-20, AC-22, AC-32), §17.3, §17.7
- **Depends on:** WI-016 (destinations, adapters, encrypted credentials) · WI-018 (the access rule) · WI-008 (jobs) · WI-012 (summaries) · WI-015 and WI-019 (sync runs) · WI-021 (time zones) · decisions OD-22 (ADR-0018, accepted under delegation), OD-34 (Confirmed)

## Outcome

When a video's summary is stored, every user who may see the video gets one message about it on each destination they have turned on: the title and channel, the overview, the key takeaways, when it was published in their time zone, and a link to YouTube, plus a link to the video's page in NT2W when the operator has set the instance's public address. A failed destination is retried on its own, honouring the platform's request to wait; a destination turned off, a paused subscription or a suspended account gets nothing; and a repeated job never sends again. Videos older than the user's first sync of the channel, found by a manual check of past dates, do not flood their chat. The Notifications page shows what happened to each destination's latest message.

## In scope

- Table `notification_deliveries`: user, video, destination, summary, its job, kind (new, initial, historical), status, attempts, sent time, last error; unique per user, video and destination. In the one migration (ADR-0004).
- `notifications.deliveries.enqueue_deliveries(session, video_id)`: in the caller's transaction, a delivery and a `delivery` job for each enabled destination of each user the access rule lets see the video. Called by pipeline chaining (WI-017) when a summary is stored; idempotent, so any later call creates only what is missing (FR-08).
- The delivery job's work, registered in `worker_main`: checks the delivery is still due and eligible (destination on, subscription on, account active, history policy), records the attempt, sends outside any transaction, records the outcome under the lease. Retryable and permanent failures as the adapter says; Telegram's `retry_after` read from the body as well as the header; the job waits at least that long (`jobs.service.RetryAfter`).
- History policy (OD-22, ADR-0018): settings `NT2W_NOTIFY_INITIAL_SYNC` (default on) and `NT2W_NOTIFY_HISTORICAL` (default off).
- The message (brief task T9, AC-32): plain text, what and why in the first two lines; the public address setting `NT2W_PUBLIC_URL`; per-platform length limits; untrusted text neutralised per platform.
- The notification key, timeout and the settings above go to the `worker` service in compose (it sends); the dispatcher, scheduler and migrate do not get them.
- The Notifications page: each destination shows its latest delivery outcome (UX-017).

## Out of scope

- Calling `enqueue_deliveries` from the summary stage, and from discovery when it finds a video that is already summarised (FR-08 row 4): pipeline chaining, WI-017.
- A worker that runs only deliveries, with its own stream (§17.3's separate queues): M3 slice 7 / M6. Until then the one `worker` service holds the key.
- Manual resend, a delivery history page and an administrator's view of deliveries: M6 (admin jobs view).
- Per-platform rate limiting beyond honouring 429 and Retry-After; per-user caps (OD-24).
- Email or any other platform (§15).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-19 | Two users following the same processed video each get their own deliveries; nothing is processed again | integration | Two users, shared channel, summary stored: one delivery per user and destination, each sent by its own job; no new summary or processing job |
| AC-20 | Telegram succeeds and Slack fails: only Slack is retried; Telegram is not sent again | integration (written first) | Fake platforms answer Telegram 200 and Slack 503; Slack's job waits to retry, Telegram's is done; the retried Slack job sends once; Telegram's request count stays 1 |
| AC-22 | A destination turned off, or a subscription paused or removed, while the job is queued gets no send; the skip is recorded | integration (written first) | Enqueue, then turn off / pause / remove / suspend, then run the job: no request, status skipped with the reason |
| AC-32 | With the public address set the message links to the video's page in NT2W and to YouTube; without it, to YouTube only | unit, integration | Message built with and without the setting; the sent request's text |
| C1 | One delivery per user, video and destination: enqueuing twice, or two jobs' messages, never send twice | integration (written first) | enqueue twice; run the same job twice; duplicate stream message |
| C2 | A crash after the platform accepted but before the outcome was saved sends again (at least once) and records that the earlier attempt's outcome was unknown | integration (written first) | The job's lease is lost after sending; the next attempt sends once more and says so |
| C3 | A permanent refusal fails the delivery and its job at once; a retryable one is retried until the attempts run out, then fails; Retry-After (header, or Telegram's body) sets the earliest retry | integration, unit | Fake platform 400, 503, 429 with header and with Telegram's body; `jobs` retry delay |
| C4 | A user who may not see the video (does not follow, paused, suspended) gets no delivery; another user's destinations are never used | integration (written first) | `two_user_library`-like data; the second user's destination receives nothing of the first user's channel |
| C5 | History policy: a video published before the user's first sync window is not sent by default; one inside it is; newer ones always are; both settings switch it | unit, integration | Classification table; settings on and off |
| C6 | Hostile text cannot add markup, mentions or links of the platform: Slack `<!here>`, `<@U…>`, `<url|text>`, `*bold*`; Google Chat `<users/all>`; `@channel`, `@here`, `@all` and Telegram `@user`; bare URLs and domains, and a fake "Read the full summary" line; control and bidirectional characters. No platform previews a link | unit (written first) | Each platform's request body for a hostile title and summary |
| C7 | The message fits each platform's limit: the takeaways are dropped from the end, then the overview is cut, never the title line or the links | unit | Long summaries, Chinese text, emoji counted as two |
| C8 | The Notifications page shows each destination's latest delivery: sent and when, or not sent and why; another user's deliveries never appear | integration, component | API list with deliveries of two users; Vitest states |
| C9 | Only the `worker` and `api` services get the notification key | integration | `docker compose config` resolves compose.yaml with `.env.example`'s placeholders; the services holding the key are exactly api and worker |

Failure cases: wrong user (C4, C8), duplicate (C1), crash after send (C2), platform failing or refusing (AC-20, C3), ineligible at send time (AC-22), hostile text (C6), a destination removed while deliveries are created (C1), a job that stopped between saving the delivery's failure and its own (C3), a job that failed with its delivery unfinished (C8).

## Interface

- Key task T9, "Act on a notification, on a phone": the message alone is enough to decide; one tap starts the video on YouTube; with an address, one tap opens the full summary after sign-in. Principle 4 (honest about the machine): the message says the summary is machine-made.
- Key task T6: the Notifications page shows the latest delivery's outcome in the row (UX-017).
- States on the page: no delivery yet · last sent · last not sent with the reason · destination off.
- Open findings for this page: UX-017 (addressed), UX-018, UX-021, UX-022 (not in scope).

## Approach

Risky work item (job claiming and retries, external side effects, untrusted text going out): failure tests first, reliability and security review.

A delivery is a row and a job. The job's work reads its delivery under the lease, checks it is still pending and still eligible, marks it `sending` and commits; then sends outside any transaction; then saves `sent` with the job's success, or records the failure under the lease and raises (`PermanentJobError` or `RetryAfter`). A `sending` row found by a later attempt means the earlier attempt's outcome is unknown: the spec chooses at-least-once (FR-08, §17.7), so it sends again and records that it did.

The history policy needs no link from a video to the run that found it: a video is *historical* for a user when it was published before their first sync's window, *initial* when it falls inside that window, and *new* after it. This is decided once, when the delivery is created, and the worker applies the settings before sending (ADR-0018).

The message is plain text on every platform. Untrusted text has control and bidirectional characters removed and a word joiner after every `@`, every `://` and every dot of a domain, so that it can neither mention nor link; Slack's text is escaped (`&`, `<`, `>`) and sent with `mrkdwn: false` and no unfurling; Google Chat gets a word joiner after every `<`; Telegram is sent without `parse_mode` and without a link preview. One message per destination: when it is too long, takeaways and then the overview are shortened, rather than splitting it into several (ADR-0018).

Every way a delivery's job can end failed leaves the delivery visibly not sent. The job's own failure path records it; an attempt that finds its delivery already failed fails the job too; and a delivery still `pending` or `sending` whose job failed by another route (a worker stopped on the last attempt) counts on the Notifications page as not sent, with a reason that says it may have arrived. `enqueue_deliveries` reads the destinations `FOR KEY SHARE`, so one removed meanwhile cannot undo the caller's transaction with a foreign key error.

## Steps

1. Work item, ADR-0018, OD-22, roadmap.
2. Failure tests first: hostile text (C6), duplicate and crash (C1, C2), ineligible (AC-22, C4), partial failure (AC-20).
3. Table and migration; `RetryAfter` in jobs; Telegram's body; the message; enqueue and the delivery work; worker registration; settings, compose, `.env.example`.
4. Last delivery on the destinations list; the page; API types.
5. Spec §10, §17.7 and the revision history; traceability.
6. `/done-check` with reliability, security, change and UX reviews.

## Progress

2026-12-08: started; built in steps 1 to 5; reviewed (reliability, security, change, UX) and the findings handled; all checks run after the last code change. In review.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test, recorded in `docs/traceability.md` for AC- criteria
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see or change what was added (C4, C8)
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`; change review)
- [x] Pages were looked at: screenshots at phone and desktop widths
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] The schema change is in `0001_initial` and builds from empty
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

Run on 2026-12-08, at 3619ce3, the last code change (the commit after it changes only this file and the roadmap):

- `make check`: exit 0. "All checks passed!", "Contracts: 1 kept, 0 broken.", "Success: no issues found in 228 source files", "1342 passed in 131.27s"; Vitest "Test Files 20 passed (20)", "Tests 205 passed (205)"; API types up to date.
- `make browser-test`: exit 0. "160 passed", "5 skipped".
- `make screenshots`: exit 0. "57 passed". Looked at: `notifications-{phone,desktop}-{light,dark}-last-delivery.png`, `notifications-phone-light-{list,tested-and-removing}.png`.
- `make stack-test`: exit 0. "stack-test passed".

Tests by criterion:

- AC-19, AC-20, AC-22, AC-32: as `docs/traceability.md` records.
- C1: `tests/integration/notifications/test_deliveries.py::test_c1_*`, including a destination held while deliveries are created.
- C2: `test_deliveries.py::test_c2_*`.
- C3: `test_deliveries.py::test_c3_*`, including the reason recorded on giving up and a failed delivery failing its job; `tests/integration/jobs/test_job_lifecycle.py::test_wi022_c3_*`; `tests/unit/notifications/test_sending.py::test_c3_*`.
- C4: `test_deliveries.py::test_c4_*`.
- C5: `tests/unit/notifications/test_history.py`; `test_deliveries.py::test_c5_*`.
- C6: `tests/unit/notifications/test_message.py::test_c6_*`, including bare links and a fake footer line.
- C7: `test_message.py::test_c7_*`.
- C8: `tests/integration/test_destination_last_delivery.py`; `frontend/src/features/notifications/notifications-page.test.tsx`.
- C9: `tests/integration/test_compose_notification_key.py`.

The two fixes found by the reliability review were each checked to fail without their fix:
- a destination held while deliveries are created;
- a failed delivery failing its job.

Reviews:

- **Reliability.**
  - Fixed: a delivery left `pending` or `sending` when its job failed by another route (crash or lease lost on the last attempt, or an unexpected error) now shows as not sent, with a reason that says it may have arrived.
  - Fixed: a destination removed while deliveries are created no longer undoes the caller's transaction (`FOR KEY SHARE`).
  - Fixed: a job that stopped between saving its delivery's failure and its own now fails on its next attempt.
- **Security.** Fixed: untrusted text could add links, and Telegram would preview the first. Links in untrusted text are now broken with a word joiner, Telegram previews nothing, and Slack unfurls nothing.
- **Change.**
  - Fixed: C9 had no test.
  - Fixed: the stuck delivery (as under Reliability).
  - Fixed: PATCH answered `last_delivery: null`.
  - Fixed: invisible characters were written literally.
  - Fixed: "Try again in a few minutes." was shown for a summary that cannot be retried.
  - Fixed: `_Message` is renamed `_Attempt`.
  - Fixed: the test helpers are moved to `support.py`.
  - Not changed: the "last attempt" rule is still repeated from the jobs module. A comment now names the coupling; `channels/sync_job.py` repeats it the same way.
- **UX.**
  - UX-017 is fixed for summaries.
  - UX-072 is fixed.
  - UX-073 is fixed in part.
  - UX-071, UX-074 to UX-078 are recorded as open.

Not verified:

- Behaviour on the real platforms, which no test contacts:
  - the length limits (Telegram 4096, Slack and Google Chat 4000);
  - Google Chat's treatment of a word joiner after `<`;
  - whether each platform's link detection stops at a word joiner;
  - Slack's webhook accepting `unfurl_links` and `unfurl_media`.
- The calls from the summary stage and from rediscovery (WI-017).
- A worker stopped by SIGTERM during a send. By reading the code, the job is given back and the next attempt sends again with `SENT_AGAIN`.

## Follow-ups

- WI-017: call `enqueue_deliveries(session, video_id)` in the transaction that stores a summary, and when discovery finds a video that is already summarised (FR-08 row 4).
- A worker for deliveries only, with its own stream, so that the key is not held by the process that runs yt-dlp (M3 slice 7 / M6).
- Owner to confirm ADR-0018 and its delegated choices:
  - one shortened message rather than splitting;
  - first-sync videos sent by default, older ones not;
  - the history switches are operator settings, not §11's per-user `notify` flag.
- Telegram could preview the YouTube link alone (`link_preview_options.url`) rather than nothing, for task T9.
- A shared "on job failed" hook for stages whose records outlive their job: deliveries and sync runs (`channels/sync_job.py`).
- UX-071, UX-073 to UX-078.
