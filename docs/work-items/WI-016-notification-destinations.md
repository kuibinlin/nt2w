# WI-016: A user adds their own Telegram, Google Chat and Slack destinations and sends each a test message

- **Status:** In progress
- **Milestone:** M5 (roadmap M5, slice 1)
- **Requirements:** FR-15 (supported destinations, test message, secrets stored securely, provider hosts only), FR-01 (each user manages their own destinations; credentials encrypted and redacted), FR-02 (destinations are private)
- **Spec sections:** §3, §9 (FR-15), §10 (notification_destinations), §11 (Notifications page, destination routes), §12 (security, maintainability), §13 (AC-24), §17.7, §17.8, §18.1 (cryptography)
- **Depends on:** WI-006 (accounts, `CurrentUser`, CSRF guard) · WI-009 (page, form, list and test patterns; cursor and ID helpers) · WI-003 (problems, generated types) · decisions OD-21 (ADR-0012, accepted under delegation), OD-07 (ADR-0002)

## Outcome

On the Notifications page a signed-in user adds a destination for Telegram (bot token and chat ID), Google Chat or Slack (webhook URL), presses "Send test message" and sees, in place, either that it was sent or what the platform said was wrong. They can turn a destination off and on, and remove it. The token or webhook URL is encrypted in the database and is never shown again after it is saved; nobody else can see, test, change or remove another person's destinations; and N2Watch sends only to the three platforms' own HTTPS hosts.

## In scope

- Table `notification_destinations` (spec §10 called it `notification_settings`; renamed after what it holds and what the API calls it, and §10 updated): user, platform, name, the encrypted credentials, a masked hint, enabled, created. In the one migration (ADR-0004).
- Credentials encrypted at rest with Fernet from `cryptography` (spec §18.1 lists it "for encrypted notification credentials"), pinned through `/dependency`; the key is a typed secret setting, `N2WATCH_NOTIFICATION_KEY`, kept outside the database. `make install` writes one into `.env`; without one, destinations cannot be saved or tested and the API says so.
- One seam for the platforms: `notifications/platforms.py` maps each platform to its notifier; a notifier is built from the fields a user typed (checked there, the same way at input and at send time), gives a masked hint, and says how to send a message and how to read a refusal. Sending is in one place (`notifications/sending.py`): HTTPS to the notifier's own host only, no redirects, no proxies from the environment, a timeout, and a result of our own type: sent, a failure worth retrying, or a permanent one.
- Routes `GET, POST /notification-destinations`, `PATCH, DELETE /notification-destinations/{id}` (name, enabled), `POST /notification-destinations/{id}/test`. The test is limited per user (a typed setting).
- The **Notifications page** (brief task T6): add (platform-specific fields), test with the result in place, turn off and on, remove (asking once, offering to turn it off instead); loading, empty, error, success, long and Chinese names; phone and desktop; axe; screenshots.

## Out of scope

- Deliveries: one record per user, video and destination, retries, and re-checking eligibility before a send: M5 slice 2 (AC-19, AC-20, AC-22). The adapters' retryable and permanent results are what it will build on.
- The message itself (format, length limits, splitting, the N2Watch link, AC-32) and notifications for initial and historical syncs: M5 slice 3 (OD-22). The test message here is a fixed two-line text.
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

2026-12-08: started.

## Done checklist

- [ ] Every criterion has a passing test, recorded in `docs/traceability.md` for AC-24
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] A second user cannot see, test or change what was added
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
