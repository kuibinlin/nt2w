# WI-009: A user follows a YouTube channel by pasting any form of its link, and manages the channels they follow

- **Status:** In progress
- **Milestone:** M2 (roadmap M2, slice 2)
- **Requirements:** FR-03 (channel management), FR-02 (shared channel, private subscription), FR-01 (authorisation in every operation)
- **Spec sections:** §3, §4 (FR-03; FR-04 for what "initial sync" will mean), §10 (channels, subscriptions), §11 (Channels page, subscription routes), §17.2, §19.2 and §19.8 (links become validated IDs at the boundary)
- **Depends on:** WI-006 (accounts and sessions, `CurrentUser`) · WI-004 (page shell) · WI-003 (problems, generated types) · decisions OD-07 (ADR-0002: cursor pagination, UUIDs in URLs), OD-08 (Confirmed), OD-28 (Confirmed: TanStack Query, React Hook Form, Zod)

## Outcome

On the Channels page a signed-in user pastes a channel link, a handle or a channel ID into one field and follows that channel at once; it appears in their list as "Waiting for first sync". They can pause, resume and remove what they follow. However the channel was written, it is stored once and shared, and nobody else can see, count, change or remove another person's subscriptions.

## In scope

- Tables `channels` (shared: unique YouTube channel ID, a name when one is known) and `subscriptions` (private: unique user and channel pair, enabled, `initial_sync_completed_at`), in the one migration (ADR-0004).
- Parsing what the user pasted, offline: `UC…` IDs, `/channel/UC…` URLs, `@handles` and `/@handle`, `/c/` and `/user/` URLs on `youtube.com`, `www.` and `m.`. Anything else (another host, a video link, a malformed ID, a port, credentials in the address) is refused with a reason.
- A handle or a `/c/` or `/user/` URL needs YouTube to find the channel ID: a `ChannelResolver` protocol, a yt-dlp implementation (yt-dlp pinned through `/dependency`), and a fake that every test uses. The raw link never reaches yt-dlp: it is given a URL built from the validated handle or name.
- `GET /subscriptions` (cursor pagination, ADR-0002; the cursor helper in `core`), `POST /subscriptions`, `PATCH /subscriptions/{id}` (enable, disable), `DELETE /subscriptions/{id}`. Subscription IDs in paths are parsed by a small `core` helper; a malformed one is "not found".
- The **Channels page**: the add field, the list with each channel's sync status, pause and resume, and removal that offers pausing first; every state designed; TanStack Query (through `/dependency`) with its provider in the signed-in layout.
- A two-user fixture in `backend/tests/integration/conftest.py` for this and later slices.

## Out of scope

- Finding a channel's videos (discovery, M2 slice 3), and running the initial sync (M2 slice 4). Until then every subscription stays "Waiting for first sync", and a channel added by its ID has no name: the name arrives with discovery or when someone adds it by handle.
- The rule over shared content ("a user sees videos from their active subscriptions only") and its reusable filter: M1 slice 7. Disabling a subscription here only records the choice.
- Limits on how many channels a user may follow or how often they may look one up on YouTube: OD-24.
- Deleting channels nobody follows any longer: OD-23.
- A browser test with a second signed-in user: the browser stack has one made-up administrator until administration (M1 slice 6) can create accounts. The API's cross-user tests cover the data; the page shows only what the API returns.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-01 | Two users subscribe to the same channel using different forms of its link: one channel record, two subscriptions | integration | One user adds a handle URL (fake resolver), the other the bare ID; count the rows |
| C1 | Every accepted form becomes the canonical `UC…` ID or a YouTube page URL built by us; other hosts, video links, malformed IDs, ports, credentials and over-long input are refused with a reason that does not repeat the input | unit | A table of accepted and refused inputs |
| C2 | A second user cannot see, change or remove the first user's subscriptions: their list holds only their own, and PATCH and DELETE of the first user's subscription answer exactly as an ID that does not exist (status and body apart from the request ID), and change nothing | integration (written first) | Two-user fixture |
| C3 | Lists are filtered in the query: a user's list, across every page, holds only their own subscriptions; no response carries a count or anything else about other users of a shared channel | integration (written first) | Several subscriptions per user, small pages |
| C4 | The same user adding the same channel twice, in any form, gets 409 `already_subscribed` and still has one subscription; two users adding a new channel at the same moment make one channel | integration | Repeat the request; two concurrent service calls |
| C5 | A handle YouTube does not know answers 422 `channel_not_found`; a failed lookup answers 502 `youtube_unavailable`; neither creates a row | integration | The fake resolver raises each error |
| C6 | Pausing and resuming change only `enabled`; removing deletes the subscription and leaves the shared channel and other users' subscriptions | integration | PATCH, DELETE, then read the tables |
| C7 | The list is paginated by an opaque cursor, newest first, with a bounded page size; a malformed cursor answers 400; a malformed subscription ID answers 404 like a missing one | unit and integration | Pages of two; a tampered cursor; `PATCH /subscriptions/not-a-uuid` |
| C8 | Signed out, every subscription route answers 401 and the page sends the person to sign in | integration and end-to-end | No cookie; `/channels` in a fresh browser |
| C9 | The Channels page shows loading, empty, error, success, paused and long or Chinese names; the add form keeps what was typed and shows the API's reason when refused; removal offers pausing first and asks once | component | Vitest with a stubbed API |
| C10 | In a real browser at phone and desktop widths: paste an ID, see the channel at once with "Waiting for first sync", pause, resume and remove it; axe passes in light and dark; nothing scrolls sideways at 320 px | end-to-end | `make browser-test` |

Failure cases: wrong user (C2, C3), duplicate (C4), bad or hostile input (C1, C7), outside service failing (C5).

## Interface

- Key task T3, "Follow a channel": paste any form of link into one field, one action; the channel appears at once with its initial-sync status and what to expect next. Principle 6: pausing is offered before removing. Principle 7: subscriptions are private, and the page says so.
- States: loading · empty · error · success · paused · waiting for first sync · long names · Chinese names · refused link · YouTube unavailable.
- Open findings for this page: none. UX-006 (no product name on a phone) concerns the shell and is the owner's to decide.

## Approach

A `channels` feature on the features line of the import contract, holding both tables: the channel is shared content keyed by its YouTube ID, the subscription is the user's own. What the user pasted is parsed by a pure function into either a channel ID (done, offline) or a YouTube page URL that we build ourselves; only the second goes to the resolver, in a thread, outside any transaction. The channel row is written with `INSERT … ON CONFLICT` on its unique ID, so two users adding it at once make one row; the subscription with `ON CONFLICT DO NOTHING` on the (user, channel) pair, so a duplicate is detected by the constraint. Every query that reads or changes a subscription has the user's ID in its `WHERE`; PATCH and DELETE of someone else's subscription change no row and raise the same "not found" as a missing one. The list is keyset-paginated on (created_at, id), newest first, so that a channel just added is at the top. The API exposes channels by their YouTube ID and builds the YouTube URL from it; there is no `url` column, since it is derived (spec §10 is a starting point, not final DDL).

On the page, the list is a TanStack Query infinite query; adding, pausing and removing are mutations that refetch the list. Removal opens a confirmation in the row that names what is lost and offers "Pause instead"; pause and resume are immediate and their own undo. The QueryClient lives in the signed-in layout, so signing out (which leaves that layout) discards every cached answer.

Risky work item (the access rule over user data): the failure tests (C2, C3) were written before the code.

## Steps

1. Pin yt-dlp and TanStack Query through `/dependency`.
2. Failure-case tests and the two-user fixture (C2, C3, C8), then the link parser with its unit tests (C1).
3. Tables and migration; cursor and ID helpers in `core`; service and routes (AC-01, C4 to C7).
4. The Channels page and its component tests (C9); API types regenerated.
5. Browser tests and screenshots (C10); `/ux-review`.
6. `/done-check`: change, security and UX reviews.

## Progress

2026-12-08: started.

## Done checklist

- [ ] Every criterion has a passing test, recorded in `docs/traceability.md` for AC-01
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see or change what was added
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths
- [ ] Dependencies added are pinned and recorded
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] The schema change is in `0001_initial` and builds from empty
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done (`change-reviewer`, `security-reviewer`, `ux-reviewer`); findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
