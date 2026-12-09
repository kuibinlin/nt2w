# WI-021: A user sets their own time zone and playback lead-in, and every page, check and link follows them

- **Status:** Done
- **Milestone:** M4 (slice 2)
- **Requirements:** FR-14 (the lead-in, clamped at zero), FR-13 (a user-configurable lead-in; times in the user's time zone), FR-01 (each user manages their own time zone and preferences), FR-02 (preferences are private), FR-04 and FR-05 (windows and daily schedules in the user's time zone), FR-06 (manual dates in the user's time zone)
- **Spec sections:** §2 (time zone row), §3, §4, §8 (FR-13, FR-14), §10 (`users.timezone`, preferences), §11 (Settings page, `GET /me`), §13 (AC-02, AC-04, AC-16, AC-17)
- **Depends on:** WI-006 (accounts, sessions, CSRF), WI-015 (initial sync window), WI-018 (`playback_url`, the library), WI-019 (schedules, manual sync), WI-020 (search date filters) · no open decision

## Outcome

On the Settings page a signed-in user chooses their time zone (the device's is suggested) and how many seconds before a moment a playback link starts. From then on their first syncs, automatic check times, the dates they ask to check or search, the dates shown on every page, and every timestamp link follow their choice. Nobody else's settings can be read or changed.

## In scope

- Two columns on `users` (§10): `timezone`, an IANA name, null until the user chooses one (the operator's `NT2W_DEFAULT_TIMEZONE` applies meanwhile); `lead_in_seconds`, 0 to 30, default 3 (FR-13's proposed default).
- `GET /preferences` and `PUT /preferences`: one resource, the signed-in user's own; identity from the session only. An unknown zone or a lead-in out of bounds is refused with 422 naming the field. `GET /me` also gives the user's time zone, for the pages.
- The user's time zone wherever the operator's default was used: the initial sync window (following and resuming a channel), the scheduler's check times and lookback (default schedules too), the catch-up fallback of a discovery job, the next check after saving a schedule, manual sync dates, search date filters, and the zone the Schedule page names. Changing the zone moves a daily schedule's next check to the next listed time in the new zone.
- The user's lead-in in every playback link (Video details, search results), through `playback_url`'s parameter.
- Dates on the pages in the user's time zone, through one shared formatting module (`frontend/src/shared/lib/formatting.ts`): library and search ages and dates, the Schedule page, Channels' first-sync date, Admin's dates.
- The **Settings page** (spec §11; design brief "Set up"): time zone, lead-in, save with feedback; every state; phone and desktop. Linked from the Account menu, where the shell already lists it.
- UX-055 (the Schedule page's time zone wording).

## Out of scope

- A summary language preference (§11 says "if supported"; summaries are in the transcript's language, FR-11).
- Display name, email or username changes; password changes (already on their own page).
- Interface language and date format preferences.
- Notification timing in the user's zone (M5 slices 2 and 3).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-16 | A match at 154,400 ms links to 151 s with the default lead-in; with a lead-in of 10, to 144 s | unit + integration | `test_playback.py`; a new user's transcript and search links carry `t=151s`, after saving 10 they carry `t=144s` |
| AC-17 | A match at 2,000 ms links to 0 s, whatever the lead-in | unit + integration | `test_playback.py`; through the API with lead-ins 0, 3 and 30 |
| C1 | A new user has the operator's time zone and a lead-in of 3; saving replaces both; the answer and `GET /me` show them | integration | `test_preferences.py` |
| C2 | Refusals: an unknown or empty zone, a path-like name, a lead-in below 0, above 30 or not a whole number answer 422 naming the field and change nothing | integration (written first) | `test_preferences.py` |
| C3 | Private: signed out 401; a cross-site `PUT` 403; a `user_id` or `id` in the body changes nothing of anyone else's; the second user never sees the first's choices | integration (written first) | `test_preferences.py` with `two_users` |
| C4 | The first sync's three dates are the user's local dates: the same moment gives different windows in Asia/Singapore and America/Los_Angeles, and a zone changed before following moves the window | integration | `test_preferences.py` (following and resuming); `test_scheduler.py` (the tick's retry of a failed first sync) |
| C5 | Schedules in the user's zone: a default schedule written by the scheduler and a saved one fire at the user's local times; across a daylight-saving change the local time holds; changing the zone moves the next check, an interval schedule keeps its next check, and the move never comes within the minimum interval of the last check | unit + integration | `test_check_times.py`; `test_scheduler.py`, `test_schedule_routes.py`, `test_preferences.py` |
| C6 | Manual dates and search date filters are the user's local dates | integration | `test_sync_requests.py`; `test_search_route.py` |
| C7 | The Settings page: loading, error, saved, refused, device zone suggested only when it differs; the dates on pages follow the user's zone | component | `settings-page.test.tsx`, `formatting.test.ts` |
| C8 | In a browser at phone and desktop widths: open Settings from the Account menu, change the lead-in and zone, save, see it confirmed; axe in light and dark; no sideways scroll at 320 px | end-to-end | `settings.spec.ts`, `accessibility.spec.ts`; screenshots |

Failure cases: wrong user (C3) · bad or hostile input (C2) · a daylight-saving change (C5) · cross-site request (C3).

## Interface

- Key tasks: "Set up" (design brief): plain form, good defaults, few choices. T2's "three seconds early" becomes the user's lead-in.
- States: loading · error (load failed; save failed; refused) · success (saved) · not saved yet · device zone differs · device zone the same.
- Open findings this touches: UX-055 (Schedule names NT2W's zone with nowhere to change it).

## Approach

- **Null means the operator's default.** A user who never chose a zone follows `NT2W_DEFAULT_TIMEZONE`, as a default schedule follows the operator's times (ADR-0015); account creation stays as it is. `accounts/preferences.py` turns a user into a `ZoneInfo` in one place. The lead-in is a plain column with a database default and a check constraint.
- **Zones are checked against the server's tz database** (`zoneinfo.available_timezones()`), so a stored zone always loads. The page offers the region names (Asia/Singapore, Europe/London, …) and UTC, from the API, so that the browser never offers a name the server refuses.
- **A `preferences` feature** holds the routes and the save, above `scheduling`, because a new zone moves the next daily check in the same transaction.
- **The frontend gets the zone once**, from `GET /me` in the signed-in layout, and passes it down in a context; the shared formatting functions take the zone as an argument. Saving invalidates the cached queries and refreshes the layout.

## Steps

1. Work item, roadmap.
2. Schema and `accounts/preferences.py`; failure tests for the routes; `GET`/`PUT /preferences`; `/me`.
3. The user's zone at every call site; the lead-in at both link builders; zone change moves the schedule; tests.
4. Shared formatting with the user's zone; the Settings page; API types; component tests.
5. Browser tests, screenshots, UX-055.
6. Done-check.

## Progress

2026-12-08: built as planned, in one session. After review: current zones only, an unloadable zone read as the default, catch-ups shared only across equal local dates, and the interface findings UX-055 and UX-067 to UX-069 fixed (UX-070 recorded as open). Failure tests first for the refusals and the cross-user cases; then the columns, the routes, every call site of the operator's zone, the lead-in at both link builders, the shared formatting, the Settings page, browser tests and screenshots.

### Decisions taken (under the owner's delegation; owner to confirm)

- **A null zone means the operator's default.** A user who never chose a zone follows `NT2W_DEFAULT_TIMEZONE`, also when the operator changes it, as a default schedule follows the operator's times (ADR-0015). Saving pins the zone shown. No ADR: it is reversible and local to `accounts/timezones.py`.
- **The lead-in is 0 to 30 seconds, default 3** (FR-13's proposed default; the bound is a judgement: longer than any useful context, short enough to stay near the moment). A database check constraint holds it too.
- **Zones are the current names of the server's tz database**: those in its `zone.tab`, and UTC (419 on this machine), which also load. Old aliases (`US/Eastern`, `Asia/Calcutta`, `Singapore`) are refused, because a newer tz database may stop shipping them. The page offers the list the API gives, so the browser never offers a name the server refuses. A stored zone that stops loading is logged and read as the operator's default, so that one user's setting can never stop the scheduler, and the user can choose again.
- **`/preferences`, one resource**, as `/schedule` is; `/me` gives the zone so that every page has it from the signed-in layout.
- **A new zone moves the next daily check** to the next listed time in the new zone, in the same transaction, never within the minimum interval of the last scheduled check; an interval, a paused schedule and a check already due are left as they are. So `preferences` sits in its own import layer above `scheduling`.
- **`playback_url`'s lead-in has no default any more**: every caller passes the user's, so a forgotten call site cannot silently use 3.
- **The discovery job's catch-up fallback** reads its first run's user's zone. Runs share a scheduled job only when their windows start at the same moment *and* their lookbacks do (the same local midnight), so the fallback is right for every run in it (FR-02): Singapore and Kuala Lumpur share, Singapore and Los Angeles do not.
- **Running text names a zone by place and offset** ("Singapore (GMT+8)"); the tz name appears only in the Settings hint. Until a user chooses, Settings and Schedule say the zone is NT2W's default (`timezone_is_default` in both answers).
- **Dates on every page** (library, search, Channels' first sync, Admin, Schedule) are written in the user's zone by `shared/lib/formatting.ts`; Admin's dates were in UTC and Channels' in the browser's zone.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see or change what was added
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths, before and after where something visible changed
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] A schema change is in the migration and builds from empty
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

Run on 2026-12-08, after the last code change (only this work item and the roadmap changed after them), with `m1-integration` already merged (nothing new on it since the branch started).

- `make check`, exit 0: "217 files already formatted"; "All matched files use Prettier code style!"; "All checks passed!"; "Contracts: 1 kept, 0 broken."; "Success: no issues found in 217 source files"; "1248 passed in 118.82s (0:01:58)"; Vitest "Test Files  20 passed (20)", "Tests  202 passed (202)".
- `make browser-test`, exit 0: "160 passed (19.2s)", "5 skipped".
- `make screenshots`, exit 0: "57 passed (14.4s)".
- Screenshots looked at: `settings-phone-light-top`, `settings-desktop-dark-top`, `schedule-phone-light-top` after the review fixes (zone named by place and offset, the default said as such, the suggestion a plain line, the Schedule zone line above the fieldset); before them `settings-phone-light-{top,refused}`, `settings-phone-dark-saved`, `settings-desktop-light-top`, `schedule-phone-light-top`. Before: the Schedule page said "Times are in your time zone, Asia/Singapore" with nowhere to change it (UX-055).
- Mutation checks (each reverted): search dates in the operator's zone fails `test_c6_search_dates_are_the_users_own_local_dates`; no reschedule on a zone change fails both C5 "moves" tests; dropping the lookback from the catch-up sharing key fails `test_wi021_c5_catch_ups_from_one_watermark_share_a_job_only_with_the_same_local_dates`; no focus move after "Use London" fails the Settings component test.
- Reviews: **change-reviewer**, ready after small fixes; all seven handled: the shared catch-up fallback (below); schedule reading and saving tested in a non-default zone; resuming and the tick's retry of a first sync tested in Los Angeles; `accounts/preferences.py` renamed `accounts/timezones.py`; FR-13's sentence reworded; the zone-name length defined once; the rare race between saving a schedule and changing the zone accepted and stated in `follow_new_timezone`'s docstring (the next check after it is in the right zone). Its notes too: `playback_url` says why the lead-in has no default; C7 asserts that other pages' answers are read again. A daylight-saving case in a user's zone was added (`test_check_times.py`). **security-reviewer**: no cross-user read or write, CSRF enforced on `PUT /preferences`, a body `user_id` ignored; two findings fixed: a shared catch-up job could fall back to another user's local dates (now shared only across equal lookbacks, tested with Singapore, Kuala Lumpur and Los Angeles), and a stored zone that stops loading could stop every tick (now logged and read as the default; tested in the tick and through the API). **ux-reviewer**: six findings; all fixed (UX-055, UX-067 to UX-069) except unsaved schedule edits lost through the Settings link, recorded as UX-070.
- Not verified: the native time zone picker on iOS or Android; 200% zoom; a tab through the page by hand (focus after "Use …" is checked by the component and browser tests); a browser other than Chromium; a real tz database update under a stored zone (simulated with a zone name that does not exist).

## Follow-ups

- UX-070: the Schedule page's "Change it in Settings" drops unsaved schedule edits.
- UX-057 stays open (browser-locale time fields on Schedule).
- An operator default that is an old alias (`NT2W_DEFAULT_TIMEZONE=Singapore`) is shown on Settings but cannot be saved unchanged; the settings check could refuse such a default at start-up.
- A browser whose ICU lacks a zone the server offers would throw when writing its offset; not seen on Chromium, not tested elsewhere.
- Coalesced scheduled jobs are now keyed by lookback too, so users in different zones no longer share one discovery of the same channel in a catch-up; the cost is one more listing per distinct local midnight.
