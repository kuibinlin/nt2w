# WI-006: An administrator created at installation signs in and out, and only an active account with a valid session reaches the API

- **Status:** In progress
- **Milestone:** M1
- **Requirements:** FR-01 (accounts, passwords, account states), §17.2 (sessions, CSRF, rate limits, enumeration)
- **Spec sections:** §3, §10 (users, sessions), §11 (Login page, auth routes), §12 (security), §17.2
- **Depends on:** WI-003 (problem details) · WI-004 (page shell, for the Login page)

## Outcome

After installation the operator creates the first administrator from the command line; there is no default password. That person signs in on the Login page, reaches the application, and signs out. A wrong password, an unknown name, a pending or suspended account, an expired or revoked session and a request from another site are all turned away, and none of them reveals whether a username exists.

## In scope

- Tables `users` and `sessions` in the one migration (ADR-0004), with only the columns this item uses: case-insensitive unique username and email, role (`admin`, `user`) and status (`pending`, `active`, `rejected`, `suspended`) as checked text.
- Argon2id hashes through pwdlib, with time, memory and parallelism as bounded settings.
- `python -m n2watch.accounts.create_admin` (and `make create-admin`): creates an active administrator once, refuses when one exists, reads the password from a prompt or standard input, never from an argument.
- `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/me`.
- Opaque sessions: a random token in an `HttpOnly`, `SameSite=Lax` cookie, `Secure` unless configured off; only its SHA-256 is stored; expiry is a setting; a new token at every login, the previous one revoked; revoked at logout.
- The `current_user` dependency that every later route uses: a valid, unexpired, unrevoked session of an active account, or 401.
- Cross-site request protection for every state-changing request, from the browser's `Sec-Fetch-Site` header.
- Failed sign-ins limited per username, whether or not the name exists.
- The Login page and sign-out in the page shell (after WI-004 is merged).

## Out of scope

- Registration, approval, suspension, role changes, password reset with forced change, the last-administrator rule and audit events: M1 slice 6, which also revokes sessions on suspension and password change.
- The access rule over shared content and the two-user harness: M1 slice 7.
- Timezone, preferences and the other user columns of §10: added by the slice that first uses them.
- A limit per client address: the API sees only the frontend's address; OD-24 sets limits after benchmarking.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | `create_admin` makes one active administrator with an Argon2id hash; a second run refuses; a short password, a malformed username or email, and a name or email that differs only in case are refused | integration | Call the command's function on a migrated database |
| C2 | The right username (in any case) and password answer 204 with a session cookie that is `HttpOnly`, `SameSite=Lax`, `Secure`, `Path=/` and expires; `GET /me` then returns the user without any hash | integration | Log in through the app, read the cookie and `/me` |
| C3 | The cookie's token is not stored; only its hash is | integration | Search the sessions table for the token |
| C4 | A wrong password and an unknown username get the same 401 `invalid_credentials` answer, and no cookie | integration | Compare the two responses, apart from the request ID |
| C5 | A pending, rejected or suspended account with the right password gets 403 `account_not_active` and no cookie | integration | One case per status |
| C6 | `/me` answers 401 `not_authenticated` with no cookie, a made-up cookie, an expired session, a revoked session, and a session whose account is no longer active | integration | One case each, the last two by changing rows |
| C7 | Logout revokes the session and clears the cookie; a new login revokes the session the browser already held | integration | Use the old cookie after each |
| C8 | After the configured number of failures for a username within the window, further attempts get 429 `too_many_attempts`, even with the right password, and the same happens for a name that does not exist | unit and integration | The limiter with a fake clock; then through the app |
| C9 | A state-changing request marked `Sec-Fetch-Site: cross-site` or `same-site`, or carrying `Origin` without `Sec-Fetch-Site`, gets 403 `cross_site_request`; same-origin, user-initiated and non-browser requests pass | unit | Requests with each header combination |
| C10 | No password, token or hash appears in a log line or a response | integration | Capture logs during login and failed login; search them |
| C11 | Invalid hashing or session settings stop start-up with a message naming the variable | unit | `load_settings` with values out of bounds |
| C12 | In the running stack, the Login page signs the administrator in and the shell's sign-out signs them out, at phone and desktop widths | manual, dated, with screenshots | `make up`, `make create-admin`, use the page |

Failure cases: wrong user (C4, C5), duplicate (C1), bad or hostile input (C1, C9), stale state (C6, C7).

## Interface

- Brief task: signing in (Login page). States: empty form, submitting, wrong credentials, account not active, too many attempts, server error.
- The page names neither which field was wrong nor whether the username exists.

## Approach

`accounts` is a feature that sits below the others: later features import its `current_user` dependency, so it is its own layer between the features and `core` in the import contract. Service functions take an `AsyncSession` and plain arguments; routes are thin. The token is 32 random bytes; the database keeps its SHA-256, which is enough for a high-entropy token and lets the lookup use an index. Login verifies against a fixed dummy hash when the username is unknown, so that timing does not reveal it. The cross-site check uses Fetch Metadata, the approach Go's `CrossOriginProtection` takes: every current browser sends `Sec-Fetch-Site`, so the frontend needs no token; a browser request that has `Origin` but no `Sec-Fetch-Site` is refused rather than guessed at. The failure limiter is in memory, per process, keyed by the normalised username; the API runs one process, and a restart clearing it is acceptable.

Risky work item: these tests were written before the code they test.

## Steps

1. Pin pwdlib through `/dependency`; settings with bounds (C11).
2. Failure-case tests (C1 to C10).
3. Tables and migration; passwords; `create_admin` (C1).
4. Sessions, login, logout, `/me`, `current_user` (C2 to C7, C10).
5. Limiter (C8) and cross-site check (C9).
6. Login page and sign-out, after WI-004 merges (C12).

## Progress

2026-12-08: started; steps 1 and 2 under way.

## Done checklist

- [ ] Every criterion has a passing test or a dated manual check
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Pages were looked at: screenshots at phone and desktop widths
- [ ] Dependencies added are pinned and recorded
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] The schema change is in `0001_initial` and builds from empty
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done (`change-reviewer` and `security-reviewer`); findings handled
- [ ] What was not verified is stated

## Evidence

## Follow-ups
