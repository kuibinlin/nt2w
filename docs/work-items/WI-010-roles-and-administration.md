# WI-010: An administrator approves, creates, suspends and resets accounts, and every such change is audited

- **Status:** In progress
- **Milestone:** M1
- **Requirements:** FR-01 (roles, account states, registration), §17.2 (administration, password reset, last administrator, audit)
- **Spec sections:** §3, §10 (users, sessions, audit_events), §11 (Admin page), §17.2, §17.8 (gate checks)
- **Depends on:** WI-006

## Outcome

An administrator sees new accounts waiting for approval as soon as they open Admin, and approves one in at most three actions from signing in (T8). They can create an account, which receives a temporary password the person must change at first sign-in; suspend and reactivate accounts; make another person an administrator or take the role away; and reset a password. A suspended account and a reset password end every session at once. The last active administrator can never be suspended or demoted. When the operator turns registration on, people can ask for an account, which waits for approval. Every approval, rejection, suspension, reactivation, role change, account creation and password reset is recorded as an audit event without any secret in it.

## In scope

- Setting `N2WATCH_SELF_REGISTRATION` (default false), in `.env.example` and compose.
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
| C6 | Registration closed: `/auth/register` answers `404`. Open: it creates a pending account that cannot sign in until approved; a taken name or email is `409 account_taken`; more than the registration limit in the window is `429` | integration | Both settings |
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

## Steps

1. Tables, setting and failure tests.
2. Administration service and routes.
3. Forced password change and registration.
4. Pages, browser tests, screenshots, `ux-reviewer`.

## Progress

2026-12-08: drafted.

2026-12-08: steps 1 to 4 built. Failure tests (C1 to C8) written and seen failing before the code; then the service, routes, pages, browser tests and screenshots. m1-integration (WI-008, WI-012, WI-013) merged in twice; conflicts in the migration, settings and compose resolved by keeping both sides.

## Done checklist

- [ ] Every criterion has a passing test or a dated manual check
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see or change what was added
- [ ] The change reads well to a newcomer
- [ ] Pages were looked at: screenshots at phone and desktop widths
- [ ] Dependencies added are pinned and recorded
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] The schema change is in `0001_initial` and builds from empty
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
