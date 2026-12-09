# WI-009: A user follows a YouTube channel by pasting any form of its link, and manages the channels they follow

- **Status:** Done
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
| C3 | Lists are filtered in the query: a user's list, across every page, holds only their own subscriptions; no response carries a count of, or anything about, the other people who follow a shared channel. (A channel's name, once anyone has looked it up, is shared content (FR-02), so it can show that the channel is known on this instance.) | integration (written first) | Several subscriptions per user, small pages |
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

2026-12-08: started. Built as planned, merged with m1-integration (WI-006, WI-008, WI-013, WI-012), reviewed by `change-reviewer`, `security-reviewer` and `ux-reviewer`, and their findings handled (below). In review.

### Decisions taken

- No `url` column on `channels`: the YouTube address is built from the channel ID when a response needs it (spec §10 is a starting point, not final DDL).
- `initial_sync_completed_at` is on the subscription now, so that the page shows "Waiting for first sync" honestly until M2 slice 4 sets it. `last_successful_discovery_at` is left to discovery (M2 slice 3).
- A channel added by its ID has no name until discovery or someone adds it by handle; the page shows the ID and "Name not known yet".
- yt-dlp was pinned without extras, since a channel lookup needs no JavaScript runtime. The download slice (WI-011) pinned the same version with `[default,deno]`; after merging there is one pin, with the extras, shared by both.
- `channel_not_found` answers 422 (what was pasted cannot be followed); `youtube_unavailable` answers 502 (YouTube failed, later may work).
- The lookup asks yt-dlp for the channel page only (`playlist_items: "0"`), so that a channel with Live or Shorts tabs is not fetched once per tab. Read in yt-dlp's source; not run against YouTube.
- Removal keeps one confirmation and offers pausing; it has no undo, because re-adding would be a new subscription and, from M2 slice 4, a new initial sync. Pause and resume are immediate and each other's undo.
- The TanStack Query provider lives in `app/(signed-in)/`: leaving the signed-in pages discards every cached answer. A 401 from any query or mutation sends the browser to sign in and back.
- Accepted (security review, low): a channel's name, once anyone has looked it up, is shared content (FR-02); a second user adding the same channel by ID sees it, which shows that the channel is known on this instance. No count and nothing about any person is revealed (C3).

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test, recorded in `docs/traceability.md` for AC-01
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see or change what was added
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths
- [x] Dependencies added are pinned and recorded
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] The schema change is in `0001_initial` and builds from empty
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done (`change-reviewer`, `security-reviewer`, `ux-reviewer`); findings handled
- [x] What was not verified is stated

## Evidence

Run in this session after the last change:

- `make check`, after merging m1-integration with WI-011: exit 0. "All checks passed!" (Ruff); "Contracts: 1 kept, 0 broken." (import-linter); "Success: no issues found in 107 source files" (mypy); "489 passed, 2 skipped" (pytest; the two skipped are WI-011's FFmpeg tests, which need FFmpeg on the machine); Vitest "Tests 69 passed (69)".
- `make browser-test`, after merging WI-012 and before WI-011 (which changes no page): "58 passed", "3 skipped" (checks that belong to the other width).
- `make screenshots`, at the same point: "21 passed", exit 0.
- `make criteria`: AC-01 is no longer listed.
- Mutation check: removing the user filter from the subscription queries in `channels/service.py` made 6 cross-user tests fail; restored.

| Criterion | Tests |
|---|---|
| AC-01 | `backend/tests/integration/test_subscriptions.py`: `test_ac01_two_users_following_one_channel_by_different_links_share_one_channel`, `test_ac01_a_bare_id_and_a_channel_url_resolve_without_youtube` |
| C1 | `backend/tests/unit/channels/test_links.py` (accepted and refused inputs; messages never repeat the input); `backend/tests/unit/channels/test_youtube.py` (the adapter's options, its answers and its errors, with yt-dlp replaced) |
| C2 | `test_c2_a_second_user_does_not_see_the_first_users_subscriptions`, `test_c2_changing_another_users_subscription_answers_like_a_missing_one_and_changes_nothing`, `test_c2_removing_another_users_subscription_answers_like_a_missing_one_and_removes_nothing`, `test_c2_the_owner_still_controls_a_channel_both_users_follow` |
| C3 | `test_c3_every_page_of_a_list_holds_only_the_users_own_subscriptions`, `test_c3_following_a_channel_someone_else_follows_reveals_no_count_and_no_person` |
| C4 | `test_c4_following_the_same_channel_twice_in_any_form_is_refused`, `test_c4_two_users_adding_a_new_channel_at_the_same_moment_make_one_channel` |
| C5 | `test_c5_a_link_that_is_not_a_channel_is_refused_before_youtube_is_asked`, `test_c5_a_handle_youtube_does_not_know_is_refused_without_a_row`, `test_c5_a_failed_lookup_is_reported_without_a_row` |
| C6 | `test_c6_pausing_and_resuming_change_only_whether_the_subscription_is_enabled`, `test_c6_removing_a_subscription_keeps_the_shared_channel_and_other_subscriptions` |
| C7 | `backend/tests/unit/test_pagination.py`; `test_c7_the_list_is_newest_first_in_pages_that_join_without_gaps_or_repeats`, `test_c7_a_page_size_out_of_bounds_and_a_malformed_cursor_are_refused`, `test_c7_a_malformed_subscription_id_answers_like_a_missing_one` (PATCH and DELETE) |
| C8 | `test_c8_every_subscription_route_needs_a_signed_in_user`, `test_c8_a_suspended_account_loses_its_subscriptions_at_once`, `test_c8_a_change_sent_from_another_site_is_refused_and_changes_nothing`; `frontend/src/app/(signed-in)/query-provider.test.tsx` (a 401 sends the person to sign in; refusals are not retried, other failures at most twice); `frontend/e2e/channels.spec.ts` (signed out) |
| C9 | `frontend/src/features/channels/channels-page.test.tsx` (16 tests: loading, empty, error, long, Chinese and unnamed channels, paused, follow, refused, unreachable, pause and resume, removal with pausing offered, focus after each action, latest failure only) |
| C10 | `frontend/e2e/channels.spec.ts` (the journey, a refused link, a duplicate, axe in light and dark); `frontend/e2e/shell.spec.ts` (no sideways scroll at 320 px on `/channels`) |

Screenshots (phone and desktop, light and dark): `frontend/screenshots/channels-{phone,desktop}-{light,dark}-{empty,list,refused-and-removing}.png`, looked at after the last change.

### Reviews

- **security-reviewer** (risky: the access rule): no IDOR, SSRF, CSRF or injection defect. Low: a known channel's name shows that it is known here; accepted and recorded above, C3 reworded. Missing tests added: a cross-site write answers 403 and changes nothing; a suspended account's session answers 401. No limit on YouTube lookups: OD-24 (follow-up).
- **change-reviewer**: ready after small fixes.
  1. A cursor holding a number or a list in place of the ID gave 500: fixed in `core/pagination.py`, with both cursors in the unit table.
  2. A malformed ID was tested on DELETE only: PATCH added.
  3. The "YouTube unavailable" test did not check the channels table: added.
  4. The query cache's 401 redirect and retry rule had no test: `query-provider.test.tsx`.
  5. A lookup could fetch several channel tabs: `playlist_items: "0"`, from yt-dlp's source, unverified against YouTube.
  6. A row's failure could pair one action's error with the other's wording: the shown failure is the latest action's.
  7. Focus was lost after removing the last channel: it moves to the field (tested).
- **ux-reviewer**: eight findings, recorded as UX-007 to UX-014 in `docs/ux/findings.md`. Seven fixed; UX-008 (tall rows on a phone) is Open for the owner, because a shorter row hides pause and remove one tap deeper.

### Not verified

- The yt-dlp resolver against YouTube (not allowed here): whether a real handle page returns `channel_id` and `channel` with `process=False`, the "does not exist" wording that maps to `channel_not_found`, and the effect of `playlist_items: "0"`. Every test uses the fake resolver or a replaced yt-dlp class.
- A browser test with a second signed-in user: the browser stack has one account until M1 slice 6.
- Screen-reader behaviour beyond what axe and the component tests check.

## Follow-ups

- OD-24: limits on lookups and on channels followed per user.
- A browser wrong-user test once administration (M1 slice 6) can create accounts.
- UX-008: row density on a phone, for the owner.
- `last_successful_discovery_at` on subscriptions with discovery (M2 slice 3).
- Run the resolver against real handles, `/c/` and `/user/` links once, when YouTube access is allowed, and record what yt-dlp returns.
- `browser-test.sh` gives the throwaway stack its own PostgreSQL password but not a Redis one, so it fails until `make install` has added `NT2W_REDIS_PASSWORD` to `.env` (found here after merging WI-008; not changed in this slice).
