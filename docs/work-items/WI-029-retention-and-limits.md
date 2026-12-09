# WI-029: An administrator purges channels no one follows, and limits protect the instance from one user or one client

- **Status:** In progress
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
- Limits on other routes (following a channel already costs a YouTube lookup but is bounded by the quota; manual sync has its own hourly limit, WI-019).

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
| C8 | Sign-in, registration and search past their per-client limit answer `429` problem details (`too_many_requests`) with `Retry-After`; another client is not affected; once the window has passed the client is admitted again; the per-username sign-in limit (WI-006) and the overall registration limit (WI-010) still hold | integration | `test_client_limits.py`, real Redis |
| C9 | The client's address is the entry `NT2W_TRUSTED_PROXY_HOPS` places from the right of `X-Forwarded-For`; with 0, or a header too short or not an address, the direct peer; entries a client wrote further left are ignored; IPv6 counts by its /64 | unit | `test_client_address.py` |
| C10 | Redis that cannot be reached admits the request and logs a warning, never a `500` | unit | `unit/test_client_limits.py` |
| C11 | Every new setting is typed and bounded, in `.env.example` and `compose.yaml`; the API does not start without Redis | unit, integration | `unit/test_client_limits.py` (the `test_c11_…` tests); `integration/test_compose_client_limits.py` (Compose resolves the file) |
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

## Done checklist

- [ ] Every criterion has a passing test (or a dated manual check), recorded in `docs/traceability.md` for `AC-` criteria
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see or change what was added
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths, before and after where something visible changed
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] A schema change is in the migration and builds from empty (while ADR-0004 holds: in `0001_initial`; afterwards a new revision, run on a database that holds data)
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
