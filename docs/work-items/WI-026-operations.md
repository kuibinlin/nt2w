# WI-026: Administrators see the queue and its failures, operators can scrape metrics, and trouble is sent to administrators before anyone asks

- **Status:** Done
- **Milestone:** M6 (roadmap M6, slice 2)
- **Requirements:** NFR operations (spec §17.8: dashboard, metrics, alerts, log rotation); FR-02 (administrators only); FR-15 (destinations reused for alerts)
- **Spec sections:** §10 (a new `alerts` table and a `heartbeats` table; a column on `processing_jobs`), §11 (Admin jobs page), §12, §17.3, §17.4, §17.7, §17.8, §18.1 (`prometheus-client`)
- **Depends on:** WI-008 (jobs), WI-010 (administration), WI-016 and WI-022 (destinations and sending), WI-019 (scheduler), WI-027 (backups: `backups.service.latest_backup`) · decisions ADR-0021 (alerts in-app, to administrators), ADR-0004 (one migration), the owner's "no Sentry" (2026-12-09)

## Outcome

An administrator opens **Admin → Jobs** and sees, per stage, how many jobs wait and how long the oldest has waited, how many succeeded, failed and needed a retry in the last 24 hours, when the scheduler last ticked, the latest failed jobs with their error class, and the alerts that are open. An operator can point their own Prometheus at `/api/metrics`. When the disk fills, the scheduler stops ticking, a queue stalls or a stage keeps failing, every administrator is told once on each of their own destinations, again only after it cleared or after a repeat interval, and the alert closes by itself when the condition clears. Container logs no longer grow without bound.

## In scope

- `processing_jobs.last_error_class`: the exception's class name, written with `last_error` (`LeaseExpired` for a reclaimed lease, `JobPostponed` for a job postponed too long), so that administrators see what kind of failure it was without its message, which can quote outside text.
- Table `heartbeats` (service, beat time): the scheduler writes its row in every tick's transaction.
- Table `alerts`: condition, subject (what it is about: a stage, a path, or nothing), message, raised, last seen, last notified, resolved; at most one open alert per condition and subject (partial unique index). In the one migration (ADR-0004).
- Package `operations`: the Admin jobs overview, the metrics, the health check and its conditions, and their routes.
- `GET /admin/jobs` (administrators only; the service checks again) and the **Admin jobs page** at `/admin/jobs`, linked from the Admin page; phone and desktop; loading, error, not-permitted and empty states; refreshed every 30 seconds.
- `GET /metrics` (`/api/metrics` through the frontend) in the Prometheus text format with `prometheus-client`: readable by an administrator's session, or with `Authorization: Bearer <NT2W_METRICS_TOKEN>` when that setting is set; off by default.
- The health check, run by the scheduler process every `NT2W_ALERT_CHECK_SECONDS` under its own advisory lock. Conditions: disk free below a percentage; scheduler heartbeat stale or missing; the oldest due job of a stage waiting too long; a stage failing repeatedly (jobs failed for good, or waiting to retry after a failed attempt, within a window); the latest backup failed, or none has worked for too long (added at the coordinator's request once WI-027 was merged). Each threshold is a typed setting in `.env.example`.
- Sending alerts to every enabled destination of every active administrator through the existing adapters and `sending.send` (`notifications.administrators.notify_administrators`).
- `logging` (json-file, bounded size and file count) on every service of `compose.yaml`; the native compose files only add ports or environment to services defined there, which inherit it.
- The scheduler service gets the notification key, its timeout, the public address and the alert settings; WI-022's C9 test now expects api, worker and scheduler (the scheduler reads administrators' credentials to send alerts, as ADR-0021 decides).

## Out of scope

- A "retry this failed job" action: not uniformly safe with the existing machinery. A failed `process_video` may already have a newer job for the same video (the partial unique index), a failed delivery is refused by its own work once its delivery is `failed`, and a failed discovery job belongs to sync runs whose request already shows the failure. Each stage needs its own rule; listed under Follow-ups.
- Discovery lag, model health and processing throughput on the page (§17.8 lists them): follow-up, after the load and benchmark slice measures what matters.
- An optional Grafana or Alertmanager profile (ADR-0021: not in the first release).
- Per-attempt history of jobs: "retried" is read from finished jobs that needed more than one attempt.
- An alert when NT2W itself is down: the operator's container health checks and host monitoring (ADR-0021).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | An administrator's `GET /admin/jobs` gives, per stage, jobs waiting, waiting to retry, running and the age of the oldest due job; per stage over the last 24 hours, succeeded, failed and retried; the scheduler's last heartbeat; the 20 latest failed jobs with stage, error class, attempts and time; and the open alerts | integration | Jobs written in each state and stage at known times; the response's numbers |
| C2 | Only an administrator may read the overview or the metrics: signed out 401, an ordinary user 403; the overview carries no `last_error` text, no email, no title or transcript. Amended 2026-12-10 (UX-083, at the owner's request): each failed job in the overview names its video, with its title, for any video, followed or not, so that administrators can trace a failure; the metrics still carry no title (`test_ux083_the_metrics_carry_no_video_title`) | integration (written first) | Requests as nobody, as an ordinary user, as an administrator; a failed job whose `last_error` holds a marker string that must not appear in the body |
| C3 | The Admin jobs page shows each section, with loading, error, not-permitted and empty states, at 375 px and 1440 px, and passes axe (WCAG 2.2 AA) | component, end-to-end | Vitest with a stubbed API; `make browser-test` adds `/admin/jobs` to its pages |
| C4 | `GET /metrics` answers the Prometheus text format with job, oldest-wait, heartbeat and open-alert gauges; a configured token reads it as a bearer; a wrong token, a token when none is configured, and a malformed header get 401 | integration, unit | Token set and unset; the scraped text parsed by `prometheus_client.parser` |
| C5 | The scheduler records its heartbeat in every tick it runs; a scheduler whose tick found the lock held records none, so that one stuck while holding it shows as stale | integration | One tick, then the `heartbeats` row; a tick under a held lock leaves none |
| C6 | A condition that becomes true raises one alert and sends one message to every enabled destination of every active administrator, and to no one else | integration (written first) | Two administrators (one suspended), an ordinary user, enabled and disabled destinations; fake platforms record the requests |
| C7 | While the condition stays true no further message is sent until the repeat interval has passed; then one more | integration (written first) | Three checks in a row; then `last_notified_at` moved back beyond the interval |
| C8 | When the condition has stayed clear for `NT2W_ALERT_CLEAR_MINUTES` the alert is resolved, with no message; when it is true again a new alert is raised and sent. A condition wavering around its threshold keeps one alert and one notice | integration (written first) | Check true, check false (still open), last seen moved back, check false (resolved), check true; true, false, true, false, true |
| C9 | Each condition fires above its threshold and not below it: disk free; scheduler heartbeat stale or missing; oldest due job of a stage with none of its jobs started meanwhile (a stage working through a backlog is not stalled); repeated failures of a stage in the window. Every condition is registered in one list; one that fails to evaluate is logged, keeps its open alerts and does not stop the others | integration, unit | Thresholds set around the values written; a fake disk; a condition whose query fails |
| C10 | A destination that fails does not stop the others or lose the alert; a notice no destination took while one failed for a passing reason, or whose sending broke, is tried again at the next check; one every destination refused waits for the repeat interval. Messages are sent with no transaction open, and hold the condition, its value and a pointer to the Admin jobs page, never transcript text, emails or secrets | integration (written first) | One platform answers 503, another 200; both 503, then 200; both 403; a cipher that breaks once; the sent bodies checked for an email, a token and the job's `last_error` marker |
| C11 | Two health checks at once raise and send once | integration (written first) | Two checks under the advisory lock, one in a held transaction |
| C12 | The scheduler keeps ticking when a health check fails or is slow (the check runs as its own task, one at a time, cancelled at stop), and runs the health check at its own interval | integration | A health check that raises; one that never ends, while ticks and the sign of life go on |
| C13 | Every service, with every profile and with the native compose files, logs with a bounded json-file driver | integration | `docker compose config` resolved with `.env.example` and each compose file combination |
| C14 | The new settings are typed and bounded; a bad value stops start-up naming the variable; the metrics token is a secret of at least 32 characters | unit | Settings built with good and bad values |
| C15 | Only api, worker and scheduler hold the notification key | integration | WI-022's C9 test, its expected set changed for ADR-0021 |
| C16 | The backup condition fires when the latest backup failed (with its reason); when the last success is older than `NT2W_ALERT_BACKUP_MAX_AGE_HOURS` (a backup that cannot reach the database records nothing); and when none has ever worked and the first account is older than that; not for a recent success after an older failure, nor on a new installation | integration | Backup runs and accounts written at known ages around the threshold |

Failure cases to test: wrong user (C2), duplicate (C7, C11), crash or interruption (C11: a check that stopped after claiming the notice does not send twice; the repeat interval re-sends), bad or hostile input (C4 tokens; C10 outside text in `last_error`), a platform failing (C10), a failing check (C12).

## Interface

- Design brief: no key task covers administration of jobs; it follows T8's Admin page: plain words, numbers a person can act on, nothing hidden behind hover. Principle 4 (honest about the machine): failures named, not softened.
- States: loading · error (with Try again) · not permitted · nothing waiting · nothing failed · no open alerts · scheduler never seen · long error class names.
- Open findings in `docs/ux/findings.md`: none for this page yet.

## Approach

Risky work item (job state, the scheduler, external messages): failure tests first for raising and sending, reliability and security review.

**Overview and metrics** read PostgreSQL only: counts grouped by stage and status, `min(available_at)` of due waiting jobs, jobs finished within 24 hours. The metrics endpoint builds a fresh `CollectorRegistry` per scrape from the same reads, so it holds no state of its own and every API process answers alike.

**The error class** is a column rather than a parse of `last_error`, because the message can quote outside text (a platform's words, an alignment mismatch) and the page must show none of it.

**Alerts.** A condition is an async function given a `CheckContext` (session, settings, a disk reader) that returns zero or more `Finding(subject, message)`. `CONDITIONS` in `operations/conditions.py` maps each condition's name to its function: adding one is a function and one entry. The health check, in one transaction under its own advisory lock, evaluates every condition (each in a savepoint; one that fails is logged and its open alerts are left as they are), opens alerts for new findings, updates the message of open ones, resolves those whose condition has stayed clear for `NT2W_ALERT_CLEAR_MINUTES` (so that a wavering value does not send a notice each time it returns), and marks the alerts due a notice (never notified, or last notified longer ago than the repeat interval) as notified. It commits, then sends with no transaction open. A notice no destination took, while one failed for a reason that may pass, or whose sending broke, is given back (its earlier `notified_at` restored, if no other check claimed it since), so that the next check tries again. The scheduler runs the check as its own task, one at a time, so that slow sends hold up neither the ticks nor the container's sign of life.

Claiming the notice before sending makes each notice at most once per claim: a crash between commit and send loses that message, and the alert is still on the Admin jobs page, in the metrics, and re-sent after the repeat interval. The alternative, marking after sending, needs the lock held across the sends (an open transaction around HTTP calls, which the backend rules forbid) or allows two schedulers to send twice. Chosen: claim, then send. Recorded here; spec §17.7's at-least-once is about deliveries of summaries.

**Scheduler heartbeat** is a row written in the tick's transaction, so the API, the page and the condition read it; the scheduler's container health check keeps its file. The stale-scheduler condition runs in the scheduler's own process, so it catches a tick that keeps failing, not a scheduler that is gone (ADR-0021: host monitoring covers that).

**Disk**: the scheduler container's `NT2W_ALERT_DISK_PATH` (default `/`), which on a single host sits on the disk Docker keeps its volumes on. An operator with volumes elsewhere mounts that path into the scheduler and points the setting at it.

**Logs**: Docker's `json-file` driver with `max-size` and `max-file`, as settings with defaults (`NT2W_LOG_MAX_SIZE=10m`, `NT2W_LOG_MAX_FILES=5`), on every service through an anchor.

## Steps

1. This work item.
2. `prometheus-client` through `/dependency`.
3. Schema: `last_error_class`, `heartbeats`, `alerts`; jobs write the class; the scheduler writes its heartbeat.
4. Failure tests first for the health check (C6, C7, C8, C10, C11), then conditions, the health check, `notify_administrators`, the scheduler loop; settings; compose.
5. The overview and metrics routes (C1, C2, C4); API types.
6. The Admin jobs page (C3); browser test page list.
7. Log rotation (C13).
8. Traceability, evidence, done checklist.

## Progress

2026-12-09: started.

2026-12-10: built in steps 1 to 8. Review (change, security, reliability) found no security problem and these, all fixed with tests:

- The health check ran inline in the scheduler loop, so slow sends held up ticks and the sign of life: it now runs as its own task, one at a time, cancelled at stop (C12).
- One failing condition (a disk path that does not exist) stopped every alert: each condition now runs in a savepoint; one that fails is logged and its open alerts stay open (C9).
- A notice that every destination failed for a passing reason waited 24 hours: it is now given back and tried at the next check; one every destination refused still waits for the repeat interval (C10).
- A condition wavering around its threshold raised a new alert and notice each time: an alert now closes only after `NT2W_ALERT_CLEAR_MINUTES` clear (C8; a new setting).
- `queue_wait` fired on a healthy backlog: it now needs no job of the stage started meanwhile (C9).
- An idle second scheduler kept the heartbeat fresh while the one holding the tick lock might be stuck: only a tick that ran beats now (C5, changed deliberately from the first version).
- The page said "Last sent to administrators" for a notice that may have reached nobody: it now says "Last tried on administrators' destinations" (C3).
- Tests added for the failed-jobs limit and order (C1), a scheduler never seen (C3), and a suspended administrator or one who must change their password on both routes (C2).

`part-two` was merged twice: WI-028's route sweep now classifies `/admin/jobs` as `ADMIN` and `/metrics` as a new `ADMIN_OR_TOKEN` class with its own test; after WI-027 the backup condition was added here at the coordinator's request (C16), and the backup service got the rotated log (C13 caught it).

2026-12-10: merged into `main` with pull request #3 (squash commit `5cb78b6`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check)
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see or change what was added (C2; the route sweep)
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking (`prometheus-client` 0.26.0, named in spec §18.1 and ADR-0021)
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] The schema change is in `0001_initial` and builds from empty
- [ ] Specification, ADRs, open decisions and code agree: the specification edits are listed under Follow-ups, not made here
- [x] Independent review done; findings handled (change, security, reliability reviewers)
- [x] What was not verified is stated

## Evidence

Run on 2026-12-10, in this worktree:

- `make check` after the merge of `part-two` and the backup condition (d156f31): format, lint, import contract, strict types and API types clean; backend 1549 passed; frontend Vitest 21 files, 227 tests passed; exit 0. Run again after the last change to this work item; see the hand-over.
- `make browser-test` after the merge: 169 passed, 5 skipped, exit 0; the Admin jobs page checked with axe at both widths, and the journey from Accounts to Jobs. The first run failed (the journey's row name matched in two tables) and was fixed by scoping it to the Queue section.
- `make screenshots`: 61 passed; `admin-jobs-{phone,desktop}-{light,dark}-{top,end}.png` in `frontend/screenshots/` looked at (phone light top, desktop dark top, phone dark end): sections in order, tables fit at 375 px, the stale scheduler badge readable in both themes. The screenshot stack runs no scheduler, so it shows "Not ticking".
- Targeted runs while building: `tests/integration/operations` 66 passed with the settings and compose tests; `tests/integration/scheduling/test_scheduler_main.py` 7 passed, five runs in a row; `tests/integration/test_every_route.py` 13 passed.
- Not run: `make stack-test` (owned by another agent); no real chat platform was sent an alert (every platform faked; a real notification is the owner's to allow); the disk condition was not tried on the target host's disk.

## Follow-ups

- **Specification edits** (for `/spec-change`; not made here): §10 gains the `alerts` and `heartbeats` tables and `processing_jobs.last_error_class`; §11 gains the Admin jobs page, `GET /admin/jobs` and `GET /metrics` with its token; §17.8 names the five alert conditions (disk, scheduler, stalled queue, repeated failures, backup), their settings, the clear period and the claim-then-send rule for alert notices; §17.7 says the scheduler also holds the notification key (ADR-0021).
- **Retry a failed job** from the Admin jobs page: one rule per stage (see Out of scope), its own work item.
- **Discovery lag, model health and throughput** on the page (§17.8), once the load and benchmark slice says what to show.
- **A notice when an alert clears**: today it resolves silently and leaves the page; an administrator who was told of trouble is not told it passed.
- **A condition that cannot be evaluated** is only logged ("alert condition failed"); an alert of its own for it would make a misconfigured `NT2W_ALERT_DISK_PATH` visible on the page.
- **Shutdown during sends:** a health check still sending when the scheduler stops is cancelled; its claimed notices wait for the repeat interval.
- **Setup guide** (WI-030 or whichever writes it): host monitoring for "NT2W is down", where `NT2W_ALERT_DISK_PATH` points when volumes live on another disk, and how to give Prometheus `NT2W_METRICS_TOKEN`.
