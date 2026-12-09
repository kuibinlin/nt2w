# WI-006: An administrator created at installation signs in and out, and only an active account with a valid session reaches the API

- **Status:** Done
- **Milestone:** M1
- **Requirements:** FR-01 (accounts, passwords, account states), §17.2 (sessions, CSRF, rate limits, enumeration)
- **Spec sections:** §3, §10 (users, sessions), §11 (Login page, auth routes), §12 (security), §17.2
- **Depends on:** WI-003 (problem details) · WI-004 (page shell, for the Login page)

## Outcome

After installation the operator creates the first administrator from the command line; there is no default password. That person signs in on the Login page, reaches the application, and signs out. A wrong password, an unknown name, a pending or suspended account, an expired or revoked session and a request from another site are all turned away, and none of them reveals whether a username exists.

## In scope

- Tables `users` and `sessions` in the one migration (ADR-0004), with only the columns this item uses: case-insensitive unique username and email, role (`admin`, `user`) and status (`pending`, `active`, `rejected`, `suspended`) as checked text.
- Argon2id hashes through pwdlib, with time, memory and parallelism as bounded settings.
- `python -m nt2w.accounts.create_admin` (and `make create-admin ADMIN_USERNAME=… ADMIN_EMAIL=…`): creates an active administrator once, refuses when one exists, reads the password from a prompt or standard input, never from an argument.
- `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/me`.
- Opaque sessions: a random token in an `HttpOnly`, `SameSite=Lax` cookie, `Secure` unless configured off; only its SHA-256 is stored; expiry is a setting; a new token at every login, the previous one revoked; revoked at logout.
- The `current_user` dependency that every later route uses: a valid, unexpired, unrevoked session of an active account, or 401.
- Cross-site request protection for every state-changing request, from the browser's `Sec-Fetch-Site` header.
- Sign-in attempts limited per username, whether or not the name exists, counted when admitted; password hashing capped in concurrency so that cost × concurrency fits the API container's memory.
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
| C9 | A state-changing request marked `Sec-Fetch-Site: cross-site` or `same-site`, or (over plain HTTP, without that header) carrying an `Origin` other than the address the browser used, gets 403 `cross_site_request`; same-origin, user-initiated and non-browser requests pass | unit | Requests with each header combination |
| C10 | No password, token or hash appears in a log line or a response | integration | Capture logs during login and failed login; search them |
| C11 | Invalid hashing or session settings stop start-up with a message naming the variable | unit | `load_settings` with values out of bounds |
| C12 | In the running stack, the Login page signs the administrator in and the shell's sign-out signs them out, at phone and desktop widths | manual, dated, with screenshots | `make up`, `make create-admin`, use the page |

Failure cases: wrong user (C4, C5), duplicate (C1), bad or hostile input (C1, C9), stale state (C6, C7).

## Interface

- Brief task: signing in (Login page). States: empty form, submitting, wrong credentials, account not active, too many attempts, server error.
- The page names neither which field was wrong nor whether the username exists.

## Approach

`accounts` is a feature that sits below the others: later features import its `current_user` dependency, so it is its own layer between the features and `core` in the import contract. Service functions take an `AsyncSession` and plain arguments; routes are thin. The token is 32 random bytes; the database keeps its SHA-256, which is enough for a high-entropy token and lets the lookup use an index. Login verifies against a fixed dummy hash when the username is unknown, so that timing does not reveal it. The cross-site check uses Fetch Metadata, the approach Go's `CrossOriginProtection` takes: browsers send `Sec-Fetch-Site` to secure origins (HTTPS and localhost), so the frontend needs no token; over plain HTTP elsewhere, where they do not, the request's `Origin` must match the address the browser used, which Next.js's proxy passes on as `X-Forwarded-Host`. The attempt limiter is in memory, per process, keyed by the normalised username, and counts an attempt when it is admitted, before the password is checked, so that a burst cannot slip past it; the API runs one process, and a restart clearing it is acceptable. Hashing runs in a thread under a semaphore (`NT2W_PASSWORD_HASH_CONCURRENCY`), and settings refuse a memory cost × concurrency above 384 MiB, inside the container's 512 MiB. A hash made at an older cost is replaced at the next successful sign-in, so that every check takes as long as the stand-in check for an unknown name.

Risky work item: these tests were written before the code they test.

## Steps

1. Pin pwdlib through `/dependency`; settings with bounds (C11).
2. Failure-case tests (C1 to C10).
3. Tables and migration; passwords; `create_admin` (C1).
4. Sessions, login, logout, `/me`, `current_user` (C2 to C7, C10).
5. Limiter (C8) and cross-site check (C9).
6. Login page and sign-out, after WI-004 merges (C12).

## Progress

2026-12-08: steps 1 to 5 built, reviewed (change and security) and fixed; the backend is done.

2026-12-08: step 6 built on `m1-integration` (WI-004's shell merged in): the Login page, the signed-in layout, the proxy's redirect without a session cookie, sign-out in the account menu. Reviewed (change, UX, security) and fixed. Ready for the owner.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Done checklist

- [x] Every criterion has a passing test or a dated manual check
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Pages were looked at: screenshots at phone and desktop widths
- [x] Dependencies added are pinned and recorded
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] The schema change is in `0001_initial` and builds from empty
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done (`change-reviewer` and `security-reviewer`); findings handled
- [x] What was not verified is stated

## Evidence

2026-12-08, macOS (Apple Silicon), Rancher Desktop. Backend only; C12 is not done.

- `make check` after the last change: Ruff "All checks passed!"; import-linter "1 kept, 0 broken"; mypy "no issues found in 38 source files"; pytest "99 passed"; ESLint, `tsc`, Vitest "11 passed"; API types up to date.
- `make stack-test`: "stack-test passed", including a new probe that a cross-site `POST /api/auth/login` through the frontend's proxy answers 403, so `Sec-Fetch-Site` reaches the API.
- C1: `tests/integration/test_accounts.py`: `test_the_first_administrator_is_active_with_an_argon2id_hash`, `test_a_second_administrator_is_refused`, `test_malformed_account_details_are_refused`, `test_a_short_password_is_refused`, `test_a_username_or_email_differing_only_in_case_is_taken`, `test_the_command_reads_the_password_from_standard_input_and_refuses_a_second_run`.
- C2: `test_signing_in_sets_a_strict_session_cookie_and_reveals_the_user`. C3: `test_only_the_hash_of_the_session_token_is_stored`.
- C4: `test_a_wrong_password_and_an_unknown_username_get_the_same_answer`; `test_a_wrong_password_for_an_account_that_is_not_active_reveals_nothing`; `test_a_hash_made_at_an_older_cost_is_replaced_at_sign_in`.
- C5: `test_an_account_that_is_not_active_cannot_sign_in` (pending, rejected, suspended).
- C6: `test_no_cookie_or_a_made_up_one_is_not_authenticated`, `test_an_expired_session_is_not_authenticated`, `test_a_session_of_an_account_no_longer_active_is_not_authenticated`; the revoked case in C7's tests.
- C7: `test_signing_out_revokes_the_session_and_clears_the_cookie`, `test_signing_in_again_revokes_the_session_already_held`.
- C8: `tests/unit/test_login_attempts.py` (fake clock, including `test_attempts_still_being_checked_count_against_the_limit`); `test_after_repeated_failures_even_the_right_password_is_refused_for_a_while` (a real and an unknown name); `test_attempts_are_counted_per_username_whatever_its_case`.
- C9: `tests/unit/test_cross_site.py`; the stack-test probe above.
- C10: `test_no_password_token_or_hash_reaches_the_logs`; by hand in the stack, `docker compose logs api` holds no password or `$argon2` after sign-ins.
- C11: `tests/unit/test_settings.py::test_out_of_bounds_account_setting_names_the_variable`, `test_hashing_that_could_exceed_its_memory_budget_names_both_variables`.
- Schema: `tests/integration/test_migrations.py::test_the_migrated_schema_matches_the_declared_tables` (Alembic's comparison: not check constraints or server defaults, as its docstring says).
- Tests able to fail, checked by breaking the code: without the active-status filter in the session query, C6's suspended case fails; with the cross-site check disabled, the three C9 refusal cases fail.
- By hand in the stack (`make db-reset` with `NT2W_SESSION_COOKIE_SECURE=false`): `create_admin` created `owner`, a second run answered "Not created: an administrator already exists"; through `http://127.0.0.1:3000/api`, sign-in as `OWNER` answered 204 with `HttpOnly; Max-Age=1209600; Path=/; SameSite=lax`, `/api/me` returned the user, a cross-site sign-in got 403, a wrong password 401, and after logout `/api/me` got 401 `not_authenticated`.

### Independent reviews

`security-reviewer` ("findings") and `change-reviewer` ("ready after small fixes"), 2026-12-08. Each finding checked against the code:

- **Concurrent sign-ins slipped past the limit** (both reviewers; real): an attempt was counted only after its password check, so a burst all passed the check. Attempts are now counted when admitted; `test_attempts_still_being_checked_count_against_the_limit`.
- **Concurrent hashing could exhaust the container's memory** (real): the default thread pool could run eight 64 MiB hashes against a 512 MiB limit. Hashing now runs under a semaphore, and settings refuse cost × concurrency above 384 MiB.
- **Timing could reveal names after the cost changes** (real): hashes at an older cost are rehashed at sign-in (pwdlib `verify_and_update`). The stand-in hash is made at start-up, so the first unknown name is not slower either (change review).
- **A pending account's wrong password was untested** (real gap): a swapped check would have revealed which names exist. New test.
- **Case variants of a username were untested against the limit** (real gap): new test.
- **C6's expired and inactive cases did not assert the code** (fair): they do now.
- **The drift test's docstring claimed more than Alembic compares** (real): it now says check constraints and server defaults are not compared.
- **`nt2w/tables.py` declared no tables** (fair): renamed `all_tables.py`.
- **`_field_of` read the constraint name defensively** (fair): it now takes a `UniqueViolation`, and any other integrity error is re-raised.
- **`make create-admin USERNAME=…` could pick up the shell's `USERNAME`** (real on Linux desktops): the variables are `ADMIN_USERNAME` and `ADMIN_EMAIL`.
- **Anyone can keep a known username refused** (accepted, low): a per-username limit lets a stranger delay the real owner for one window at a time. The alternative, a softer limit for a browser that held a session, adds state for a case the deployment (10 to 100 known people) makes unlikely. Recorded against OD-24, which sets per-client limits.
- Noted: two `create_admin` runs at once are not tested; the table lock is PostgreSQL's own guarantee.

### Step 6: the Login page and sign-out

2026-12-08, same machine.

- `make check` after the last change: Ruff "All checks passed!"; pytest "167 passed" (WI-003 to WI-007 merged in); Vitest "50 passed"; ESLint, `tsc` and API types clean.
- `make browser-test`: "42 passed, 3 skipped" (the skips are width-specific shell tests on the other width). `make screenshots`: "17 passed".
- C12: proved in a real stack by `e2e/login.spec.ts` at phone and desktop widths, which replaces the planned manual check: a signed-out visit to `/search?q=hello` lands on `/login?next=…` and returns there after sign-in; wrong details get one message that names neither field; sign-out returns to the Login page, and the old cookie, put back, no longer works (the session is revoked, not only the cookie cleared); a failed sign-out says so and stays on the page; `next=//evil.example/` lands on the feed. Screenshots `frontend/screenshots/login-{phone,desktop}-{light,dark}[-refused].png`, looked at 2026-12-08: top-aligned, the refusal shown below the button, the password cleared and focused, the username kept.
- Unit tests: `src/features/accounts/login-form.test.tsx` (both fields asked for, success and return, refusal, account not active, too many attempts, server failure with a reference, unreachable, submitting state, show password); `sign-in-path.test.ts` (open-redirect cases including `/..//evil.example` and `/%2e%2e//evil.example`); `src/proxy.test.ts` (redirect without a cookie, the Login page let through, the path header replaced).
- axe passes on the Login page, with and without the error, in both themes and widths (`e2e/accessibility.spec.ts`).

Reviews of step 6, 2026-12-08: `change-reviewer`, `ux-reviewer`, `security-reviewer` (three low findings, nothing higher). Handled:

- **A failed sign-out was swallowed** (security and change; real): on a shared computer the person would walk away signed in. It now says so and stays (`a failed sign-out says so and stays on the page`).
- **A browser navigation did not re-check the session** (change; real): client navigations do not render the layout again. The proxy now sends any page without a session cookie to the Login page; the layout still checks the session with the API.
- **The layout's comment presented it as the access check** (security; real): Next.js can render a page without its layout. The comment now says the API decides, page by page.
- **`safeNextPath` relied on Next.js to collapse `/..//host`** (security; defence in depth): the path is now resolved as a browser would, and anything leaving the site goes to the feed.
- **Errors in the layout or the Login page had no error page** (change; real): a root `app/error.tsx`.
- **The form's wire types were written by hand** (change): they come from the generated schema.
- **Untested states** (change): account not active, submitting.
- **Two browser-test runs shared one project and port** (change): each run has its own project and a free port.
- **Form usability** (UX): `enterkeyhint`, autocorrect off, the password cleared and focused after a refusal, a show-password control, the message below the button so the fields do not move, the page top-aligned, a subtitle when a page is waiting.
- Not done: telling the person how many attempts remain (UX). It would tell a stranger the limit; the 429 message already says how long to wait.
- Not done: refusing a `Host` that is not the deployment's own (security, low; DNS rebinding on a LAN could let an anonymous outsider trip the sign-in limit through a visitor's browser). It needs a public-address setting, which the deployment guide (M6) and notification links (FR-14) will need anyway. Follow-up below.
- Not tested here: that a regular user does not see Admin in the menu; WI-010 adds regular users and the test.

## Follow-ups

- Security hardening with the public-address setting (M5 or M6): refuse requests whose `Host` is not the configured one (DNS rebinding), and add `frame-ancestors 'none'`. The back-forward cache can show a signed-in page after sign-out until it is reloaded.

- OD-24 (M6): per-client and global sign-in limits; the per-username limit lets a stranger delay a known user's sign-in for a window at a time.
- `make install` writes `NT2W_SESSION_COOKIE_SECURE=false` for this machine; the deployment guide (M6 slice 7) must say to set it true behind HTTPS.
