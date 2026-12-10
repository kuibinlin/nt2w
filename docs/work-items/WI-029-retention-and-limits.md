# WI-029: An administrator purges channels no one follows, and limits protect the instance from one user or one client

- **Status:** Done
- **Milestone:** M6 (slice 6)
- **Requirements:** FR-02 (retention of shared content), FR-01 (administrators only), FR-03, FR-12 (the routes limited), §17.2 (rate-limit authentication and registration), §11 ("rate-limit expensive requests, sensible caps")
- **Spec sections:** §3, §10 (channels, audit_events), §11 (Admin page), §12, §16, §17.2, §17.8
- **Depends on:** WI-006 (sign-in and its per-username limit), WI-009 (channels), WI-010 (Admin page, audit events), WI-019 (the manual-sync limits), WI-020 (search) · decisions OD-23 (Decided, ADR-0019), OD-24 (Decided in part, ADR-0020)

## Outcome

On the Admin page an administrator sees the channels no one follows any more, with how many videos each holds and when it was last followed, and can purge one: its videos, transcripts, summaries, jobs and deliveries are deleted for good, after one confirmation, and the purge is audited. A channel someone follows, even paused, can never be purged, not even by a follow that arrives during the purge. One user can follow at most `NT2W_CHANNELS_PER_USER` channels, and one client can sign in, ask for an account and search only so often; past a limit the answer is a calm `429` with the time to wait.

## In scope

- `channels.last_followed_at`, set when a subscription is removed; audit action `channel_purged`.
- A `retention` feature: list unreferenced channels (no subscription rows at all), purge one (ADR-0019). Routes `GET /admin/unreferenced-channels` and `DELETE /admin/unreferenced-channels/{channel_id}`, administrators only.
- The Admin page section "Channels no one follows", with its confirmation, loading, empty and error states, at 375 px and 1440 px.
- The quota on channels followed per user, refused with `409 channel_limit_reached`.
- Per-client limits on `POST /auth/login`, `POST /auth/register` and `GET /search`, counted in Redis, refused with `429 too_many_requests` and `Retry-After` (ADR-0020); the client's address read as described under Approach.
- Settings in `core/settings.py`, `.env.example` and `compose.yaml`; the interface's message for each refusal.

## Out of scope

- An automatic sweep of unreferenced content: ADR-0019 says never; disk pressure is an operations alert (WI-026, ADR-0021).
- Purging a single video, or content of a followed channel.
- Numeric SLOs (OD-24's open part, M6 slice 5 on the deployment host).
- The setup guide's paragraph on `NT2W_TRUSTED_PROXY_HOPS` behind a reverse proxy: release documents (M6 slice 7). Listed under Follow-ups.
- Limits on other routes (manual sync has its own hourly limit, WI-019; following a channel is not limited in rate, see Follow-ups).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | A channel with any subscription row, enabled or paused, is never purged: `409 channel_followed`, nothing deleted | integration (written first) | `retention/test_purge.py`: purge a followed and a paused channel; `retention/test_purge_routes.py`: the `409` |
| C2 | A follow at the moment of a purge: if the follow commits first, the purge is refused and nothing is deleted; if the purge locks the channel first, the follow waits, then makes a new channel row with its own first sync, and nothing of the old channel survives | integration (written first) | `retention/test_purge.py`: two sessions; the other side held open at a lock, waiting on PostgreSQL's lock table, not on time |
| C3 | Only an active administrator lists or purges: a regular user `403`, signed out `401`, a purge sent from another site `403`; an administrator demoted before the purge commits is refused; nothing is deleted | integration (written first) | `retention/test_purge.py` (the service), `retention/test_purge_routes.py` (the routes) |
| C4 | Work running for a purged channel saves nothing and brings no row back: a summary job whose model answers after the purge; a discovery job whose YouTube answer comes after the purge; a message for a deleted job is dropped | integration (written first) | `retention/test_purge_during_work.py`: the real stage code with a fake model and a fake source held at an event |
| C5 | A purge deletes the channel and everything that hangs off it in one transaction: videos, transcript segments, summaries, notification deliveries, every job of its videos and its sync runs with their outbox events, its sync runs, and sync requests left without runs; other channels' content, users' destinations and other requests stay; one `channel_purged` audit event with the channel's YouTube ID, name and video count | integration | `retention/test_purge.py`, `retention/test_purge_routes.py` |
| C6 | The list holds only channels with no subscription rows, oldest last-followed first, each with its video count and last-followed time; an unknown or malformed ID answers `404` | integration | `retention/test_purge.py`, `retention/test_purge_routes.py`; `test_subscriptions.py::test_wi029_c6_…` (the time is set) |
| C7 | A user following `NT2W_CHANNELS_PER_USER` channels is refused one more with `409 channel_limit_reached` and nothing is written; two follows at once for the last place make one; a channel already followed is still answered as such; removing one frees a place; another user is not affected | integration (written first) | `test_channel_quota.py` |
| C8 | Sign-in and registration past their per-client limit, and search past its per-account limit, answer `429` problem details (`too_many_requests`) with `Retry-After`; another client or account is not affected; once the window has passed the client is admitted again; with no trusted proxy, one client cannot lock others out; searches by someone not signed in count for no one; the per-username sign-in limit (WI-006) still holds | integration | `integration/test_client_limits.py`, real Redis |
| C9 | The client's address is the entry `NT2W_TRUSTED_PROXY_HOPS` places from the right of `X-Forwarded-For`; with 0, or a header too short or not an address, the direct peer; entries a client wrote further left are ignored; IPv6 counts by its /64 | unit | `test_client_address.py` |
| C10 | Redis that cannot be reached admits the request and logs a warning, never a `500`; one that does not answer holds the request up only once, briefly | unit | `unit/test_client_limits.py` |
| C11 | Every new setting is typed and bounded, in `.env.example` and `compose.yaml`; the API does not start without Redis, and says at start when it cannot tell clients apart | unit, integration | `unit/test_client_limits.py` (the `test_c11_…` tests); `integration/test_compose_client_limits.py` (Compose resolves the file) |
| C12 | The interface: the section's loading, empty, error and list states; a purge asks once, naming what is lost, and announces its outcome; a refused purge says why and reloads the list; sign-in, registration and search show the API's calm message on `429`; following past the quota says so | component | `features/admin/unreferenced-channels.test.tsx`, `login-form.test.tsx`, `registration-form.test.tsx`, `search-page.test.tsx`, `channels-page.test.tsx` (the `WI-029 C12` tests) |
| C13 | In a browser at phone and desktop widths, the Admin page with its new section passes axe in light and dark, and a purge works end to end | end-to-end | `accessibility.spec.ts` (Admin is in its page list); `admin.spec.ts`: `an administrator purges a channel no one follows, …` (axe with the question open and after the purge) |

Failure cases: a follow during a purge (C2), a referenced channel (C1), a non-administrator (C3), work running for a purged video (C4), two follows at the quota (C7), a forged `X-Forwarded-For` (C9), Redis down (C10).

## Interface

- Key tasks: none of T1 to T9 directly; T8's page (Admin) gains a section. Admin is "stock components, functional, no polish beyond clarity" (design brief); principle 7: a destructive action says what will be lost and asks once.
- States: loading · empty ("Someone follows every channel") · error · list · purging · purged (announced) · refused (followed again) · long and Chinese channel names.
- Open findings in `docs/ux/findings.md` for the Admin page: read before building; none addressed here.

## Approach

**Purge.** One transaction, in the lock order a worker uses, so that a purge and a worker saving its result take turns instead of deadlocking: first the channel's jobs (`FOR UPDATE`: a worker saving an outcome locks its job row first), then the channel row (`FOR UPDATE`: following upserts that row, so a follow and a purge take turns), then the re-check that no subscription row exists, then the deletes (videos with their cascades, sync runs, empty sync requests, jobs with their outbox events, the channel) and the audit event. A worker that held a purged job finds its lease gone: its heartbeat stops the work, and `complete_job` raises `LeaseLost` before its result is written, so nothing comes back. A follow that waited on the channel's row finds it deleted when the purge commits, and PostgreSQL's `INSERT … ON CONFLICT` then inserts a new row: the follow succeeds with a new channel and its own first sync.

**Last followed.** A channel has no record of its followers once they leave, so `channels.last_followed_at` is set when a subscription is removed. For an unreferenced channel it is when the last follower left.

**Per-client limits.** A fixed window per client and route in Redis: `INCR` and `EXPIRE … NX` in one transaction; the count past the limit is refused with the key's remaining time as `Retry-After`. Redis may forget (ADR-0020); a Redis error admits the request and logs a warning.

**The client's address.** Next.js forwards `/api` requests with the headers the browser sent and adds no `X-Forwarded-For` of its own (checked in Next.js 16.5's `proxy-request.js`: no `xfwd`; the `x-forwarded-for ??=` in `base-server.js` is not on the rewrite path), and the API publishes no port, so every request reaches it through the frontend. The API therefore trusts `X-Forwarded-For` only as far as the operator says: `NT2W_TRUSTED_PROXY_HOPS` is the number of reverse proxies in front of the frontend that append the address they see (Caddy, nginx with `$proxy_add_x_forwarded_for`, Traefik), and the client is the entry that many places from the right. Entries further left are the client's own and ignored. With 0 (the default: the stack is published on 127.0.0.1 only) the client is the direct peer, the frontend, so every request counts as one client; behind a reverse proxy the operator sets 1.

**Channels followed per user.** Checked in the transaction that inserts the subscription, after the insert (so "already followed" keeps its answer), under a lock on the user's row so that two follows at once cannot both take the last place. `409`, not `429`: nothing becomes possible by waiting; ADR-0020 says `429` for every limit, which fits rate limits only (Follow-ups).

## Steps

1. This work item.
2. Schema: `channels.last_followed_at`, `channel_purged`; removing a subscription sets the time.
3. Failure tests for the purge (C1 to C4), then the retention service and routes (C5, C6).
4. Failure tests for the quota (C7), then the quota.
5. Client address (C9) and per-client limits (C8, C10), settings (C11), compose.
6. API types; the Admin section and the 429 messages (C12); browser tests and screenshots (C13).
7. Done-check.

## Progress

2026-12-10. Steps 1 to 6 built on branch `worktree-agent-a8c4251ad98f4142b`, each committed with its tests; `part-two` merged in, with WI-028's route sweep (the two purge routes are classified `ADMIN` there).

Decisions taken while building (routine; the owner asked for them to be recorded here):

- **The re-check is its own statement, after the locks.** ADR-0019 says the purge re-checks "inside the same query". Under READ COMMITTED a sub-select in the locking `SELECT … FOR UPDATE` reads the statement's snapshot, taken before the lock wait, so it misses a subscription committed while the purge waited. A separate `SELECT EXISTS` after the lock sees it. Shown by mutation: with the check folded into the locking query, C2's "follow commits first" test fails with an `IntegrityError` from a half-done purge.
- **Lock order: jobs, then the channel, then the re-check.** A worker saving a result locks its job row first, then writes video rows; locking the channel's jobs first means a purge and a worker take turns instead of deadlocking. The jobs are those of the channel's videos and of its sync runs.
- **Sync requests left with no runs are deleted;** a request that also covered another channel keeps its other runs. Users' notification destinations are never touched; deliveries go with their videos.
- **The quota answers `409 channel_limit_reached`, not `429`.** Waiting does not make a place; removing a channel does. ADR-0020 says `429` for every limit (Follow-ups).
- **The API now needs `NT2W_REDIS_URL`.** It counts per-client requests in the broker's Redis, as ADR-0020 decides. `create_app_from_environment` stops with a message naming the variable when it is missing. The shared `Settings` keep it optional, so that tools and tests that build an app without Redis count nothing (`test_job_settings.py::test_the_api_settings_do_not_need_redis` became `test_the_shared_settings_do_not_need_redis`, deliberately: the API's own start-up check is `unit/test_client_limits.py::test_c11_the_api_refuses_to_start_without_redis`).
- **The client's address** is as in Approach. With the default `NT2W_TRUSTED_PROXY_HOPS=0`, every request reaches the API from the frontend container, so clients cannot be told apart. One counter for all of them would let one stranger lock everyone out of signing in (security review). So with 0, sign-in and registration are **not counted per client**: the per-username sign-in limit and the overall registration limit still hold, and the API logs a warning at start naming the variable. Behind a reverse proxy the operator sets 1, and the per-client limits apply.
- **Search is counted per signed-in account, not per client** (`NT2W_SEARCH_ACCOUNT_LIMIT`, `NT2W_SEARCH_ACCOUNT_WINDOW_MINUTES`). A search needs an account, so the account is the fair unit. The limit runs after authentication, so requests from someone not signed in are refused with `401` before anything is counted. ADR-0020 says "per client" for search (Follow-ups).
- **Purge, second pass over the jobs** (change and reliability reviews): the first locking statement reads a snapshot taken before it waits, so it missed jobs that a worker it waited for had committed (a summary job after a transcript). After the channel is locked, the purge locks the channel's jobs again, and deletes those. No new job can appear after that: every new job of a channel comes from a job or a follow of that channel. The new test failed before the fix with one orphaned job.
- **Redis that does not answer** holds a request up once, for `REDIS_TIMEOUT_SECONDS`: the reliability review expected redis-py 8.2.0's default retries to multiply that. Measured on this machine, a server that accepts and never answers, and an address nothing answers (192.0.2.1), each took 0.51 s with one connection attempt. Nothing was changed; a test now holds it to that bound.
- **The list is not paginated.** Unreferenced channels are few, since a channel enters it only when its last follower leaves.
- The browser tests and screenshots seed one channel no one follows per Playwright project (`frontend/e2e/library-seed.sql`), so that each project purges its own. `scripts/browser-test.sh` raises the search limit, since every test searches as the one browser-test account.
- `accounts.administration._require_administrator` became public, `require_administrator`, so that the retention service uses it rather than a copy.

2026-12-10: merged into `main` with pull request #3 (squash commit `5cb78b6`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check), recorded in `docs/traceability.md` for `AC-` criteria (no `AC-` criterion here; two gate rows added there)
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see or change what was added (the routes are administrators' only: `retention/test_purge_routes.py`, the route sweep; the quota counts only one's own subscriptions)
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths (a new section: no "before")
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking (none added: `redis` was already a dependency)
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] A schema change is in the migration and builds from empty (`0001_initial`; `test_migrations.py` passed in `make check`)
- [ ] Specification, ADRs, open decisions and code agree: not yet. The spec edits and ADR-0020's three departures are under Follow-ups.
- [x] Independent review done; findings handled
- [x] What was not verified is stated (below)

Not verified: `make stack-test` (owned by another agent), so the API's start with `NT2W_REDIS_URL` in the full stack and the start-up warning were seen only in tests; the Next.js claim about `X-Forwarded-For` was checked in its source, not on a live stack behind a real reverse proxy; the screenshots after the question's wording change.

## Evidence

All run on 2026-12-10 in this worktree.

- `make check`, after the last code change (`part-two` merged in, the review fixes made): exit 0. Ruff "All checks passed!"; import contracts "1 kept, 0 broken"; mypy "Success: no issues found in 258 source files"; backend pytest "1506 passed"; Vitest "21 passed" files, "233 passed" tests; API types up to date.
- `make browser-test`, after the review fixes: "165 passed", "5 skipped". `admin.spec.ts` "an administrator purges a channel no one follows, …" passed at phone and desktop width, with axe run with the question open and after the purge. `accessibility.spec.ts` passed for Admin with the new section in light and dark.
- `make screenshots`: "61 passed". `frontend/screenshots/admin-unreferenced-{phone,desktop}-{light,dark}-{list,confirm}.png` were looked at (phone light list, phone dark question, desktop light list). Taken before the question's wording was corrected from "with their transcripts and summaries" to "every transcript and summary"; not taken again.
- Route sweep (WI-028): `pytest tests/integration/test_every_route.py`, "12 passed", with both purge routes classified `ADMIN`.
- Mutation checks, each run and then undone:
  - The subscription re-check folded into the locking `SELECT`: C2's "follow commits first" test failed with an `IntegrityError`.
  - Without the second pass over the jobs: `test_c5_jobs_a_worker_makes_while_the_purge_waits_for_it_are_purged_too` failed, `assert 1 == 0` (one orphaned job). It passes with the fix.
  - Without the lock on the user's row: `test_c7_two_follows_at_once_for_the_last_place_make_one` failed; both follows made a subscription.
- Redis that does not answer, measured by hand with a script against the counter: a server that accepts and never answers, 0.51 s, one connection; 192.0.2.1:6379, 0.51 s.
- Independent reviews: change, security and reliability reviewers, on `90a5908..HEAD` before the fixes. Handled:
  - The purge's orphaned jobs (change and reliability reviews): fixed and tested.
  - One shared counter at hops 0 (security and change reviews): search is now per account; sign-in and registration are not counted per client without a trusted proxy; a warning at start.
  - The quota race test that did not hold a follow at a lock (reliability review): fixed and mutation-checked.
  - The administrator check copied into retention (change review): now uses `require_administrator`.
  - The lock comment and the impossible `None` check in `follow_channel` (change review): rewritten.
  - The Redis retry delay (reliability review): measured, not present; guarded by a test.
  - Follow churn (security review) and the purge/destination deadlock (reliability review): under Follow-ups.

## Follow-ups

- **ADR-0020, three departures**, recorded in ADR-0024 and confirmed by the owner on 2026-12-10 (pull request #3):
  - The quota answers `409 channel_limit_reached`; the ADR says every limit answers `429`.
  - Search is counted per account, not per client.
  - With no trusted proxy, sign-in and registration are not counted per client at all.
- **Follow churn** (security review, low; it predates this item): following and removing channels over and over costs a YouTube lookup and a first sync each time, and the quota does not bound how often. "Out of scope" above was wrong to say the quota bounds it. A per-account hourly limit on follows, checked before the YouTube lookup (like WI-019's manual syncs), would. Needs the owner's word, as a new limit.
- **A purge and a destination's removal** can deadlock on the same notification deliveries; PostgreSQL then aborts one, which answers `500` and can be repeated (reliability review, noted). Nothing is lost.
- **Specification edits** (`/spec-change`, not made here): §10 `channels.last_followed_at` and the `channel_purged` audit action; §11 the routes `GET /admin/unreferenced-channels` and `DELETE /admin/unreferenced-channels/{channel_id}`, the Admin page's new section and the `409`/`429` answers; §16 and §17.8 the retention text, pointing to ADR-0019; §17.2 per-client limits and `NT2W_TRUSTED_PROXY_HOPS`.
- **Setup guide (M6 slice 7):** set `NT2W_TRUSTED_PROXY_HOPS=1` behind one reverse proxy that appends `X-Forwarded-For`. Until then sign-in and registration are not counted per client.
- **Load test (WI-030) and stack test:** an account that searches more than 60 times a minute is refused; raise `NT2W_SEARCH_ACCOUNT_LIMIT` in their environment, as `scripts/browser-test.sh` does, if they do. The API now needs `NT2W_REDIS_URL`, which `compose.yaml` gives it. `make stack-test` was not run here (another agent owns it).
- **Redis carries a small counting workload** next to the queue, as ADR-0020 decides. `.claude/rules/infra.md` says "no cache workload on the same instance". The counters are bounded keys with a TTL, not a cache, but the rule's wording could say so.
- Purge-list pagination, if an instance ever holds many unreferenced channels.
