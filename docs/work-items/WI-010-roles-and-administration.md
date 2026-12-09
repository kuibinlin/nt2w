# WI-010: An administrator approves, creates, suspends and resets accounts, and every such change is audited

- **Status:** Done
- **Milestone:** M1
- **Requirements:** FR-01 (roles, account states, registration), §17.2 (administration, password reset, last administrator, audit)
- **Spec sections:** §3, §10 (users, sessions, audit_events), §11 (Admin page), §17.2, §17.8 (gate checks)
- **Depends on:** WI-006

## Outcome

An administrator sees new accounts waiting for approval as soon as they open Admin, and approves one in at most three actions from signing in (T8). They can create an account, which receives a temporary password the person must change at first sign-in; suspend and reactivate accounts; make another person an administrator or take the role away; and reset a password. A suspended account and a reset password end every session at once. The last active administrator can never be suspended or demoted. When the operator turns registration on, people can ask for an account, which waits for approval. Every approval, rejection, suspension, reactivation, role change, account creation and password reset is recorded as an audit event without any secret in it.

## In scope

- Setting `NT2W_SELF_REGISTRATION` (default false), in `.env.example` and compose.
- `users.must_change_password`; table `audit_events` (actor, action, target, time, redacted details).
- API, administrators only (`403 not_permitted` for anyone else):
  - `GET /admin/accounts`: the list, waiting accounts first.
  - `POST /admin/accounts`: creates an active account and returns its temporary password once.
  - `POST /admin/accounts/{id}/approve|reject|suspend|reactivate|reset-password`.
  - `PUT /admin/accounts/{id}/role`.
- API, for everyone:
  - `GET /auth/registration` says whether registration is open.
  - `POST /auth/register` creates a pending account when it is open. Registration is limited per window across all requests.
  - `POST /auth/password` changes one's own password, clearing the forced change and ending the person's other sessions.
- While a password must change, every route except `/me`, `/auth/password` and `/auth/logout` answers `403 password_change_required`.
- Pages:
  - **Admin**: waiting accounts first, then the rest; create account; actions per account.
  - **Change password**: reached from the account menu, and forced after a reset or creation.
  - **Request an account**: linked from the Login page only while registration is open.
- The Admin entry in the account menu shows how many accounts are waiting.

## Out of scope

- Job and failure views on the Admin page: M6 slice 2.
- Deleting accounts: not in the specification; suspension covers it.
- Email delivery or verification: future features (FR-01).
- Per-client rate limits: OD-24.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | A regular user gets `403 not_permitted` from every admin route, and cannot change their own role or status through any route | integration | Each admin route as a user; role escalation attempts |
| C2 | Approve, reject, suspend and reactivate move only between the states the specification allows; any other move is `409 invalid_state` | integration | Each allowed move, and a disallowed one per action |
| C3 | Suspension, and a password reset, revoke every session of that account at once | integration | Sign the account in, act, use the old cookie |
| C4 | The last active administrator cannot be suspended or demoted, by themselves or anyone | integration | Try both; then with a second administrator, it works |
| C5 | An account created by an administrator, or whose password was reset, must change its password before anything but `/me`, the password change and sign-out works; the change clears the flag and ends its other sessions | integration | Create, sign in, call a route, change, call again |
| C6 | Registration closed: `/auth/register` answers `404`. Open: it creates a pending account that cannot sign in until approved; a taken name or email answers like a new one (`204`) and creates nothing; more than the registration limit in the window is `429` | integration | Both settings |
| C7 | Every administrative action writes one audit event with actor, action and target, and no password, hash or token | integration | Act; read the table |
| C8 | Temporary passwords are random, at least 16 characters, and shown once: never stored, logged or returned again | integration | Response, table, logs |
| C9 | Admin page: waiting accounts are listed first under their own heading; approving takes one action from the page; at phone and desktop widths, axe passes | browser | `make browser-test` |
| C10 | Change-password and Request-an-account pages work at both widths, and axe passes | browser | `make browser-test` |

Failure cases: wrong user (C1), duplicate (C6), invalid state (C2), last administrator (C4), hostile input (C6, C8).

## Interface

- T8: from signing in, Account → Admin → Approve.
- States: waiting accounts and none waiting; an action failing; the temporary password shown once, with a copy button and a plain statement that it will not be shown again.
- Admin pages use stock components, functional, no polish beyond clarity (brief, "Where the effort goes").

## Approach

Account administration lives in `accounts` (`accounts/administration.py` for the service functions, `accounts/admin_routes.py` for the routes), since it changes the same tables and sessions. An `AdminUser` dependency builds on `CurrentUser`. State moves are one table of allowed transitions. The last-administrator rule locks the users table for the change, as `create_first_administrator` does. Audit events are written in the same transaction as the change they record. A temporary password is `secrets.token_urlsafe(12)` (16 characters).

Risky work item: failure tests first; `security-reviewer` as well as `change-reviewer`.

### Refined while building (2026-12-08)

- **Every administrative change locks the users table**, not only suspension and demotion: one rule that is plainly right, and administrative changes are rare. Reading accounts goes on; a sign-in's update waits the few milliseconds.
- **A rejected account can be approved after all.** The specification lists the states but not the moves; reversing a rejection is safer than leaving a name and email taken for ever. Nothing leads back to pending.
- **A role change to the role the account already has changes nothing and records nothing.**
- **The password change asks for the current password** (the temporary one, when forced), and its guesses count against the per-username sign-in limit, so that a stolen session cannot be used to guess the password. A new password equal to the current one is refused.
- **The password change, and the audit, also record `password_changed`** (actor and target the same person): a security event the specification's "redacted administrative/security events" covers.
- **`/me` gains `must_change_password` and `waiting_accounts`** (null for anyone not an administrator), so that the shell can redirect and show the count without a second request.
- **The account list is not paginated**, against ADR-0002's "list endpoints paginate by cursor": an installation has tens of accounts, the waiting ones must all be seen at once, and the cursor helper is being built in `core` by WI-009 in parallel. Follow-up below.
- **The Admin page reads its data in a server component** with the person's cookie (as the signed-in layout already does) and refreshes with `router.refresh()` after each change; TanStack Query (OD-28) arrives with WI-009, in parallel. Follow-up below.
- **The Change password page sits outside the page shell**, like the Login page: while the change is forced the navigation would lead nowhere, and the page offers "Sign out instead".
- **The registration limit reuses the sign-in limiter** (`LoginAttempts`) with a single key for every request.
- **C6 changed after review: a taken name or email is not `409`.** Spec §17.2 says registration must not reveal which usernames or emails exist. The request answers `204` like any other and creates nothing; the password is hashed either way so the timing matches. `account_taken` stays for an administrator creating an account.
- **A temporary password is 20 characters from an alphabet without look-alikes** (no i, l, o, 0 or 1; about 99 bits), replacing `token_urlsafe(12)`, which a person reading it aloud or typing it on a phone would get wrong.
- **An administrator cannot reset their own password** (`409 invalid_state`; the page offers no such action): the reset would end their own session and its one-time password with it. They change it from the Account menu.
- **Rights are checked again under the lock**: the administrator's row is refreshed after `LOCK TABLE`, so one demoted or suspended by another administrator a moment earlier is refused (`NotPermitted`).
- **The password change is a conditional update** on the hash that was verified, so a reset landing between the check and the write is not overwritten; the person is then asked to sign in again.
- **A waiting account trying to sign in is told it is waiting for approval**, not that the details are wrong; only after the password was verified, so it reveals nothing to a guesser.

## Steps

1. Tables, setting and failure tests.
2. Administration service and routes.
3. Forced password change and registration.
4. Pages, browser tests, screenshots, `ux-reviewer`.

## Progress

2026-12-08: drafted.

2026-12-08: steps 1 to 4 built. Failure tests (C1 to C8) written and seen failing before the code; then the service, routes, pages, browser tests and screenshots. m1-integration (WI-008, WI-012, WI-013) merged in twice; conflicts in the migration, settings and compose resolved by keeping both sides.

2026-12-08: change, security and UX reviews; findings fixed (see Evidence). m1-integration merged a third time, now with WI-009: problem codes, settings, `main.py`, the signed-in layout (forced-change redirect kept, `QueryProvider` added), traceability and the e2e page lists resolved by keeping both sides; API types regenerated. WI-009's subscription routes take `CurrentUser`, so the forced change holds them back too; a test now shows it. Status: in review.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test or a dated manual check
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] A second user cannot see or change what was added
- [x] The change reads well to a newcomer
- [x] Pages were looked at: screenshots at phone and desktop widths
- [x] Dependencies added are pinned and recorded (none added)
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] The schema change is in `0001_initial` and builds from empty
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

Checks, run on 2026-12-08 after the last code change (merge of m1-integration with WI-009, and the test added after it):

- `make check`: Ruff "All checks passed!"; import-linter "Contracts: 1 kept, 0 broken."; mypy "Success: no issues found in 114 source files"; pytest "670 passed"; Vitest "Tests 86 passed (86)"; API types up to date.
- `make browser-test`: "76 passed", "3 skipped" (phone and desktop; axe at WCAG 2.2 AA on Admin, Change password, Request an account).
- `make stack-test`: "stack-test passed" (clean clone, migrations from empty, stack up, checks, tear down).
- `make screenshots`: "33 passed". Looked at: Admin with requests waiting (phone, light), the temporary password shown with focus on its heading (desktop, dark), the account menu with "Change password" and the waiting count (desktop, light), the forced Change password page (phone, dark), Admin as a regular user (phone, light), and Channels after the merge (phone, light).

Criteria:

| Criterion | Tests |
|---|---|
| C1 | `test_administration.py`: `test_a_regular_user_is_not_permitted_any_administrative_route`, `test_nobody_signed_in_is_asked_to_sign_in_on_every_administrative_route`, `test_a_regular_user_cannot_raise_their_own_role_or_status_through_their_own_routes`, `test_the_new_state_changing_routes_refuse_a_request_from_another_site`, `test_an_administrator_removed_while_acting_is_refused_under_the_lock`; `site-navigation.test.tsx` and `admin.spec.ts`: a regular user sees no Admin |
| C2 | `test_an_allowed_move_changes_the_status`, `test_any_other_move_is_an_invalid_state_and_changes_nothing`, `test_an_unknown_account_is_not_found` |
| C3 | `test_suspension_ends_every_session_of_the_account`, `test_a_password_reset_ends_every_session_and_the_old_password` |
| C4 | `test_the_last_active_administrator_cannot_be_suspended_or_demoted`, `test_with_another_active_administrator_one_can_be_demoted_or_suspended`, `test_two_administrators_suspending_each_other_at_once_leave_one_active` |
| C5 | `test_a_created_account_must_change_its_password_before_anything_else`, `test_a_reset_password_must_be_changed_too` (admin and user; admin routes and subscriptions), `test_a_password_change_needs_the_current_password_and_a_different_new_one`, `test_a_password_change_checked_before_a_reset_does_not_overwrite_it`, `test_guessing_the_current_password_is_limited_like_signing_in`; `change-password-form.test.tsx` |
| C6 | `test_registration_is_closed_by_default`, `test_an_open_registration_creates_an_account_that_waits_for_approval`, `test_a_taken_name_or_email_is_answered_like_a_new_one_and_creates_nothing`, `test_malformed_details_are_refused_field_by_field`, `test_registrations_beyond_the_limit_are_refused_for_a_while`, `test_a_request_for_an_account_cannot_choose_its_role_or_status`; `registration-form.test.tsx` |
| C7 | `test_every_administrative_action_writes_one_audit_event`, `test_a_password_change_is_audited_as_its_owner` |
| C8 | `test_a_temporary_password_is_random_long_and_never_kept_or_shown_again` |
| C9 | `admin.spec.ts` (request, approve with one action and a status line, create, temporary password focused), `accessibility.spec.ts` (Admin) |
| C10 | `admin.spec.ts` (forced change, request an account), `accessibility.spec.ts` (Change password, Request an account) |

Each new guard was removed once and its test seen failing: the table lock, revocation on suspension, the forced-change check, the last-administrator check, the hash condition on the password change, the refresh under the lock, and the silent answer to a taken name or email.

Reviews (`change-reviewer`, `security-reviewer`, `ux-reviewer` from screenshots at both widths), and what was done:

- Registration revealed taken names and emails (security, change): fixed; C6 refined.
- A reset could be overwritten by a password change checked just before it (security): fixed with the conditional update.
- An administrator demoted meanwhile could still act (security): fixed by checking again under the lock.
- An administrator could reset their own password and lose the one-time password with their session (change, UX): refused by the API, hidden on the page.
- The service functions trusted the route for authorisation (change): each now checks the administrator itself.
- No test of the forced change for a regular user (change): added, parametrised.
- Account rules repeated in three forms (change): one shared module.
- Focus did not move to the temporary password; no status after Approve or Reject; a waiting account was told its details were wrong; the desktop waiting count was hard to see; look-alike characters in temporary passwords; wording on Login and the not-permitted page (UX): all fixed.
- A dead test parameter, the limiter's docstring, a parameter name (change, minor): fixed.
- Not done, with reasons under Follow-ups: a `next` for the voluntary password change; `422` rather than `404` for a malformed body while registration is closed; releasing a rejected account's name and email.

Not verified: the pages by keyboard alone beyond what the browser tests drive; dark mode of the Admin page at phone width was captured but only the desktop dark capture was looked at; real concurrent load on the table lock beyond the two-administrator race test.

## Follow-ups

- Paginate the account list with WI-009's cursor helper (ADR-0002) once an installation could have more than a page of accounts.
- Move the Admin page's reads and changes onto TanStack Query (OD-28), now that WI-009 has brought it.
- Parse account IDs in admin paths with WI-009's `parse_resource_id`, so a malformed ID answers `404` like an unknown one rather than `422`.
- A rejected request keeps its username and email taken (security review): decide whether rejected accounts are deleted after a while, and show administrators that a requested email is unverified.
- `/auth/register` answers `422` for a malformed body before it answers `404` for closed registration; harmless, but it shows the route exists.
- The voluntary Change password page returns to the feed, not to the page it was opened from.
- Registration and sign-in limits are per username or global, not per client (OD-24).
