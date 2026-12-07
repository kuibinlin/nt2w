# WI-021: A user sets their own time zone and playback lead-in, and every page, check and link follows them

- **Status:** In progress
- **Milestone:** M4 (slice 2)
- **Requirements:** FR-14 (the lead-in, clamped at zero), FR-13 (a user-configurable lead-in; times in the user's time zone), FR-01 (each user manages their own time zone and preferences), FR-02 (preferences are private), FR-04 and FR-05 (windows and daily schedules in the user's time zone), FR-06 (manual dates in the user's time zone)
- **Spec sections:** §2 (time zone row), §3, §4, §8 (FR-13, FR-14), §10 (`users.timezone`, preferences), §11 (Settings page, `GET /me`), §13 (AC-02, AC-04, AC-16, AC-17)
- **Depends on:** WI-006 (accounts, sessions, CSRF), WI-015 (initial sync window), WI-018 (`playback_url`, the library), WI-019 (schedules, manual sync), WI-020 (search date filters) · no open decision

## Outcome

On the Settings page a signed-in user chooses their time zone (the device's is suggested) and how many seconds before a moment a playback link starts. From then on their first syncs, automatic check times, the dates they ask to check or search, the dates shown on every page, and every timestamp link follow their choice. Nobody else's settings can be read or changed.

## In scope

- Two columns on `users` (§10): `timezone`, an IANA name, null until the user chooses one (the operator's `N2WATCH_DEFAULT_TIMEZONE` applies meanwhile); `lead_in_seconds`, 0 to 30, default 3 (FR-13's proposed default).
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
| C4 | The first sync's three dates are the user's local dates: the same moment gives different windows in Asia/Singapore and America/Los_Angeles, and a zone changed before following moves the window | integration | `test_subscriptions.py` |
| C5 | Schedules in the user's zone: a default schedule written by the scheduler and a saved one fire at the user's local times; across a daylight-saving change the local time holds; changing the zone moves the next check, an interval schedule keeps its next check, and the move never comes within the minimum interval of the last check | unit + integration | `test_check_times.py`; `test_scheduler.py`, `test_schedule_routes.py`, `test_preferences.py` |
| C6 | Manual dates and search date filters are the user's local dates | integration | `test_sync_requests.py`; `test_search_route.py` |
| C7 | The Settings page: loading, error, saved, refused, device zone suggested only when it differs; the dates on pages follow the user's zone | component | `settings-page.test.tsx`, `formatting.test.ts` |
| C8 | In a browser at phone and desktop widths: open Settings from the Account menu, change the lead-in and zone, save, see it confirmed; axe in light and dark; no sideways scroll at 320 px | end-to-end | `settings.spec.ts`, `accessibility.spec.ts`; screenshots |

Failure cases: wrong user (C3) · bad or hostile input (C2) · a daylight-saving change (C5) · cross-site request (C3).

## Interface

- Key tasks: "Set up" (design brief): plain form, good defaults, few choices. T2's "three seconds early" becomes the user's lead-in.
- States: loading · error (load failed; save failed; refused) · success (saved) · not saved yet · device zone differs · device zone the same.
- Open findings this touches: UX-055 (Schedule names N2Watch's zone with nowhere to change it).

## Approach

- **Null means the operator's default.** A user who never chose a zone follows `N2WATCH_DEFAULT_TIMEZONE`, as a default schedule follows the operator's times (ADR-0015); account creation stays as it is. `accounts/preferences.py` turns a user into a `ZoneInfo` in one place. The lead-in is a plain column with a database default and a check constraint.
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

## Done checklist

- [ ] Every criterion has a passing test, recorded in `docs/traceability.md` for `AC-` criteria
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see or change what was added
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths, before and after where something visible changed
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] A schema change is in the migration and builds from empty
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
