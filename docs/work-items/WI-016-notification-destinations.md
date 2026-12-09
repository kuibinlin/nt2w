# WI-016: A user adds their own Telegram, Google Chat and Slack destinations and sends each a test message

- **Status:** Done
- **Milestone:** M5 (roadmap M5, slice 1)
- **Requirements:** FR-15 (supported destinations, test message, secrets stored securely, provider hosts only), FR-01 (each user manages their own destinations; credentials encrypted and redacted), FR-02 (destinations are private)
- **Spec sections:** §3, §9 (FR-15), §10 (notification_destinations), §11 (Notifications page, destination routes), §12 (security, maintainability), §13 (AC-24), §17.7, §17.8, §18.1 (cryptography)
- **Depends on:** WI-006 (accounts, `CurrentUser`, CSRF guard) · WI-009 (page, form, list and test patterns; cursor and ID helpers) · WI-003 (problems, generated types) · decisions OD-21 (ADR-0012, accepted under delegation), OD-07 (ADR-0002)

## Outcome

On the Notifications page a signed-in user adds a destination for Telegram (bot token and chat ID), Google Chat or Slack (webhook URL), presses "Send test message" and sees, in place, either that it was sent or what the platform said was wrong. They can turn a destination off and on, and remove it. The token or webhook URL is encrypted in the database and is never shown again after it is saved; nobody else can see, test, change or remove another person's destinations; and NT2W sends only to the three platforms' own HTTPS hosts.

## In scope

- Table `notification_destinations` (spec §10 called it `notification_settings`; renamed after what it holds and what the API calls it, and §10 updated): user, platform, name, the encrypted credentials, a masked hint, enabled, created. In the one migration (ADR-0004).
- Credentials encrypted at rest with Fernet from `cryptography` (spec §18.1 lists it "for encrypted notification credentials"), pinned through `/dependency`; the key is a typed secret setting, `NT2W_NOTIFICATION_KEY`, kept outside the database. `make install` writes one into `.env`; without one, destinations cannot be saved or tested and the API says so. <!-- gitleaks:allow: that is the setting's name, not a key -->
- One seam for the platforms: `notifications/platforms.py` maps each platform to its notifier; a notifier is built from the fields a user typed (checked there, the same way at input and at send time), gives a masked hint, and says how to send a message and how to read a refusal. Sending is in one place (`notifications/sending.py`): HTTPS to the notifier's own host only, no redirects, no proxies from the environment, a timeout, and a result of our own type: sent, a failure worth retrying, or a permanent one.
- Routes `GET, POST /notification-destinations`, `PATCH, DELETE /notification-destinations/{id}` (name, enabled), `POST /notification-destinations/{id}/test`. The test is limited per user (a typed setting).
- The **Notifications page** (brief task T6): add (platform-specific fields), test with the result in place, turn off and on, remove (asking once, offering to turn it off instead); loading, empty, error, success, long and Chinese names; phone and desktop; axe; screenshots.

## Out of scope

- Deliveries: one record per user, video and destination, retries, and re-checking eligibility before a send: M5 slice 2 (AC-19, AC-20, AC-22). The adapters' retryable and permanent results are what it will build on.
- The message itself (format, length limits, splitting, the NT2W link, AC-32) and notifications for initial and historical syncs: M5 slice 3 (OD-22). The test message here is a fixed two-line text.
- Replacing a destination's credentials in place: remove it and add it again. Rotating the encryption key: a follow-up (spec §17.7 asks for a rotation procedure; it belongs with backup and restore, M6 slice 3).
- Limits on how many destinations a user may have: OD-24.
- A browser test with a second signed-in user (the browser stack has one account until M1 slice 6); the API's cross-user tests cover the data.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-24 | Testing each destination reports success or failure without exposing its token or webhook secret | integration, unit | For each platform: a test against a faked platform that accepts and one that refuses; neither the answer, the list, the logs nor any error carries the secret |
| C1 | A second user cannot list, test, change or remove the first user's destinations: each answers exactly as an ID that does not exist, and nothing changes or is sent | integration (written first) | Two-user fixture; the fake platform records every request |
| C2 | Credentials are stored only encrypted: the table holds no part of the token or URL in clear except the masked hint; they are never returned after creation; a wrong key cannot read them | integration, unit | Read the row directly; compare every response with the secret; decrypt with another key |
| C3 | Only the platforms' own hosts are accepted: other hosts, look-alike and Unicode hosts, IP literals, user-info tricks, ports, `http`, extra paths and queries, control characters and over-long input are refused with a reason that does not repeat the input | unit (written first) | A table of hostile webhook URLs, bot tokens and chat IDs |
| C4 | At send time the stored details are checked again and the request can go only to the platform's host over HTTPS; redirects are not followed and proxies from the environment are not used | unit | A notifier whose host is changed is refused before any request; a 3xx answer is a permanent failure and its `Location` is never requested; the client ignores `HTTPS_PROXY` |
| C5 | Each adapter classifies the platform's answer: 2xx sent; 408, 429 and 5xx and an unreachable or slow platform retryable (with `Retry-After` when given); 3xx and other 4xx permanent, with the platform's own words and no secret | unit | `httpx2.MockTransport` per platform and status |
| C6 | Testing is limited per user: past the configured number within an hour the API answers 429 with `Retry-After`, and nothing is sent; another user is not affected | unit, integration | Fake clock; two users |
| C7 | Turning a destination off and on, and renaming it, change only that; removing deletes it; the list is paginated by cursor, newest first; a malformed ID answers like a missing one | integration | PATCH, DELETE, pages of two, `not-a-uuid` |
| C8 | Signed out, every destination route answers 401; a change sent from another site answers 403 and changes nothing; the page sends a signed-out person to sign in | integration, end-to-end | No cookie; `sec-fetch-site: cross-site`; `/notifications` in a fresh browser |
| C9 | The Notifications page shows loading, empty, error, success, off, long and Chinese names; the add form shows the fields of the chosen platform, keeps what was typed and shows the API's reasons by field when refused, and clears the secret once saved; the test result appears in the destination's row; removal asks once and offers turning off | component | Vitest with a stubbed API |
| C10 | In a real browser at phone and desktop widths: add a Slack destination, see it listed with its hint and never its URL, test it (the test request is answered by the browser test, so nothing leaves the machine), turn it off and on, remove it; axe passes in light and dark; nothing scrolls sideways at 320 px | end-to-end | `make browser-test` |

Failure cases: wrong user (C1), hostile input (C3, C4), platform failing or refusing (C5), too many tests (C6), wrong or missing key (C2).

## Interface

- Key task T6, "Get notified somewhere": add a destination, press Test, see success or the provider's error in place; the secret is never displayed again. Principle 6: the page says plainly that destinations are private and that a notification sends summary text outside this server (FR-16). Principle 7: secrets are write-only.
- States: loading · empty · error · success · off · long names · Chinese names · refused fields · test sent · test failed (permanent and retryable) · too many tests · notifications not set up on this server.
- Open findings for this page: none. UX-006 concerns the shell; UX-008 (tall rows) is the Channels page's, but the same question arises here.

## Approach

ADR-0012 closes OD-21: native adapters on httpx2, which the backend already uses, instead of Apprise 2.x, whose ten packages bring a second HTTP stack (requests) whose redirects, proxies and URL logging would have to be controlled from outside. A `notifications` feature on the features line of the import contract. A notifier holds one destination's validated credentials; it is built by the same function from what the user typed and from what was decrypted, so the check at input is the check at send time. Webhook URLs are parsed strictly (printable ASCII, `https`, a network location exactly equal to the platform's host, a path and query of the platform's exact shape) and rebuilt by us from their parts; the raw text is never requested. httpx2 logs each request's URL at INFO, which would put a bot token in the logs, so its logger is held at WARNING.

The test route checks the user's limit first (so that it reveals nothing about IDs), reads the destination in the user's query, closes the transaction, then sends. A failed test is a successful request with `sent: false` and the reason; only the API's own refusals are problems.

Risky work item (secrets, SSRF, user data): the cross-user tests (C1) and the hostile-URL tests (C3) were written before the code.

## Steps

1. ADR-0012 and OD-21; pin `cryptography` through `/dependency`.
2. Failure tests first: hostile input (C3) and the cross-user tests (C1).
3. Credentials, the notifiers, sending, the table and migration, service and routes (AC-24, C2 to C8); settings, `.env.example`, compose, `make install`.
4. The Notifications page and its component tests (C9); API types regenerated.
5. Browser tests and screenshots (C10); `/ux-review`.
6. `/done-check`: change, security and UX reviews.

## Progress

2026-12-08: started. ADR-0012 and OD-21; `cryptography` 51.0.1 pinned. Failure tests first (C1, C3), then credentials, notifiers, sending, table, service and routes; the Notifications page; browser tests and screenshots. Merged m1-integration twice (WI-010, then WI-014). Done-check: three reviews, findings handled below. In review.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Decisions taken

All under the owner's delegation; the owner to confirm.

- OD-21 → ADR-0012: native adapters on httpx2, not Apprise (spec §2, §9, §16, §17.7, §18, §20 edited).
- The table is `notification_destinations`, with a name, a masked hint and a creation time (spec §10 edited to match).
- `NT2W_NOTIFICATION_KEY` is optional in settings (without it, adding and testing answer 503 `notifications_not_configured`), but compose requires it and `make install` creates it. Only the API service receives it.
- Defaults: a platform has 10 seconds to answer; 10 test messages per user per hour, counted in memory and before the ID is read, in the same sliding-window limit as sign-in.
- PATCH changes the name and on/off only; credentials are changed by removing and adding again.
- A test may be sent to a destination that is off. A refused test is `200` with `sent: false` and the platform's words, sanitised (control characters removed, every form of the secret hidden, 200 characters at most), followed by what to do.
- The hint shows the last four characters of the token or webhook secret, and the Telegram chat ID or Google Chat space ID.
- The page puts the form first and the list under it, as Channels does.

## Done checklist

- [x] Every criterion has a passing test, recorded in `docs/traceability.md` for AC-24
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see, test or change what was added
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths
- [x] Dependencies added are pinned and recorded
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] The schema change is in `0001_initial` and builds from empty
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done (`change-reviewer`, `security-reviewer`, `ux-reviewer`); findings handled
- [x] What was not verified is stated

## Evidence

**Checks, run after the last change (2026-12-08, after merging m1-integration at `34ba5e1`):**

- `make check`: exit 0. "All checks passed!" (Ruff); "Contracts: 1 kept, 0 broken."; "Success: no issues found in 148 source files" (mypy); backend "904 passed in 62.46s"; Vitest "Test Files 12 passed (12)", "Tests 99 passed (99)".
- `make browser-test`: exit 0. "90 passed", "3 skipped" (the skips are the shell's width-specific tests in the other project).
- `make screenshots`: exit 0. "37 passed".

**Criteria and their tests:**

| Criterion | Tests |
|---|---|
| AC-24 | `backend/tests/integration/test_notification_destinations.py`: `test_ac24_*` (each platform); `backend/tests/unit/notifications/test_sending.py`: `test_ac24_*` |
| C1 | `test_notification_destinations.py`: `test_c1_*` (list, PATCH, DELETE, test, each answering exactly like a missing ID; nothing changed or sent) |
| C2 | `test_ac24_c2_a_saved_destination_returns_a_hint_and_never_its_secret` (reads the row), `test_c2_without_a_key_destinations_cannot_be_saved_or_tested`, `test_c2_under_another_key_a_test_is_refused_without_sending_and_the_operator_is_told`; `tests/unit/notifications/test_credentials_and_limits.py`: `test_c2_*` |
| C3 | `tests/unit/notifications/test_destination_fields.py` (hostile tables); `test_c3_*` through the API |
| C4 | `test_sending.py`: `test_c4_*` (changed host refused before any request; redirect not followed; no proxy mounted from `HTTPS_PROXY`/`ALL_PROXY`) |
| C5 | `test_sending.py`: `test_c5_*` (status table, `Retry-After`, unreachable, slow and undecodable answers, the platform's words with advice) |
| C6 | `test_credentials_and_limits.py`: `test_c6_*` (fake clock); `tests/unit/test_sliding_window.py`; integration `test_c6_*` (two users) |
| C7 | `test_notification_destinations.py`: `test_c7_*` |
| C8 | `test_notification_destinations.py`: `test_c8_*` (signed out, cross-site, forced password change); `frontend/e2e/notifications.spec.ts` signed-out test |
| C9 | `frontend/src/features/notifications/notifications-page.test.tsx` (13 tests) |
| C10 | `frontend/e2e/notifications.spec.ts`; `accessibility.spec.ts` (Notifications page, light and dark); `shell.spec.ts` (`/notifications` at 320 px) |

**Mutation check:** removing the user filter from `service._destination` and `list_destinations` made all six C1 tests fail; restored.

**Screenshots looked at** (`frontend/screenshots/notifications-{phone,desktop}-{light,dark}-{empty,added,list,tested-and-removing,refused}.png`): before the review fixes the desktop row cut off a long name and the message after adding was off screen on a phone (UX-015, UX-019). After: the form comes first, the message sits under Add with the new row just below (`notifications-phone-light-added.png`), names are shown in full, and the refusal ends with what to do. Dark mode reads cleanly.

**Reviews:**

- `security-reviewer`: one low finding. The key was in the environment of every backend container, including the worker that handles downloaded media. Fixed: only the `api` service receives it. Missing tests it named (API under a wrong key) added.
- `change-reviewer`: ready after small fixes. Fixed: the duplicated limiter (now `core/sliding_window.SlidingWindowLimit`, used by sign-in, account requests and test messages); the wrong-key path tested at the API, with a warning that names only the destination ID and a message that points at the key; the proxy test now checks that no proxy transport is mounted; the "platform's words" test checks the words and `[hidden]`; spec §10 updated; `math.ceil`; a misleading comment; `httpx2.DecodingError` caught (any `RequestError`); `split_platform_url` raises the field refusal itself. Not changed: the Zod enum in the form repeats the three platform names that `platforms.ts` lists (small; the API refuses anything else).
- `ux-reviewer`: minor issue on the key task. Recorded as UX-015 to UX-022: UX-015 (sev 3), UX-016, UX-019 and UX-020 fixed here; UX-017, UX-018, UX-021 and UX-022 open.

**Commit note:** `9253756` (the §10 spec edit) also carries the staged move of `login_attempts.py` to `core/sliding_window.py` and the removal of `notifications/limits.py`, which belong to `789cb29`; the tree at `9253756` alone does not import. History was not rewritten.

**Not verified:**

- No real platform was contacted: the platforms' answers, their error bodies and how they quote secrets back are from documentation and fakes. A provider quoting only part of a secret would not have it hidden.
- Apprise's internals were not read; ADR-0012 rests on its dependency list (`uv pip compile`).
- Telegram's `parameters.retry_after` in the JSON body is not read; only the `Retry-After` header is.
- DNS rebinding is not checked at resolve time; the hosts are fixed constants and TLS verifies them.
- A screen reader was not used; axe passes, and announcements are `role="status"` and `role="alert"`.
- The browser journey answers the test request inside the browser, so the real test route is exercised by the integration tests only.

## Follow-ups

- Key rotation procedure (spec §17.7): M6 slice 3.
- A cap on destinations per user, and the test-message limit, under OD-24.
- Read Telegram's `retry_after` from the body when deliveries retry (M5 slice 2).
- Deliveries need the key in whichever service sends them (M5 slice 2); compose gives it to the API only today.
- A browser test with a second user (M1 slice 6).
- Message length, format and splitting for real summaries (M5 slice 3), with a review of what a hostile transcript can do to the message.
- Open UX findings UX-017, UX-018, UX-021, UX-022.
