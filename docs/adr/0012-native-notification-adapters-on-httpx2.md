# ADR-0012: Send notifications through three small native adapters on httpx2, not Apprise

- **Status:** Accepted under delegation, 2026-12-08; confirmed by the owner on 2026-12-11
- **Date:** 2026-12-08
- **Decided by:** the agent building WI-016, under the owner's delegation ("use your own judgement"); the owner confirms at hand-over
- **Closes:** OD-21
- **Spec sections affected:** §2 (Notifications row), §9 (FR-15), §17.7, §18 (Apprise row)

## Context

NT2W sends to exactly three platforms: the Telegram Bot API, Google Chat incoming webhooks and Slack incoming webhooks (FR-15). Each is one HTTPS POST of a small JSON body. The specification recommends Apprise 2.x but says it is "a proposed unified library, not a mandatory selection", with "direct native HTTP adapter fallback if needed" (§17.7). It also requires, against SSRF, that requests go only to the platforms' approved HTTPS hosts, that redirects are not followed, and that a token or webhook URL is never exposed (§17.7, §17.8). Those are the properties a choice of library must make easy to enforce and to test.

Checked on 2026-12-08: resolving `apprise==2.0.1` for Python 3.15 adds ten packages (apprise, requests, requests-oauthlib, oauthlib, urllib3, idna, charset-normalizer, certifi, markdown, pyyaml, click) of which the backend has none. httpx2 2.18.0 is already a runtime dependency (the summary adapter, WI-012). Apprise's own handling of redirects and proxies was not read in this session.

## Options considered

| Option | For | Against |
|---|---|---|
| Apprise 2.x | One library for many platforms; message formatting per platform | Ten new packages and a second HTTP stack (requests) to patch and audit; destinations expressed as Apprise URLs that we would have to build and parse anyway; redirect following, proxies from the environment and URL logging live inside requests and Apprise and would have to be controlled from outside; its success and failure are a boolean plus log lines, so retryable and permanent failures would have to be recovered from its logs |
| Native adapters on httpx2 | No new package; one client configured in one place with `follow_redirects=False`, `trust_env=False` and a host check before each request; each adapter is about fifty lines that build one request and read one answer into our own result type (sent, retryable, permanent); tested with `httpx2.MockTransport`, so no test touches the network | We write and maintain three adapters and follow each platform's API changes ourselves; a fourth platform is a new adapter rather than a configuration string (the specification rules out others, §15) |

## Decision

The notification adapters are native: one file per platform in `backend/src/nt2w/notifications/`, registered in one mapping (`platforms.py`), all sending through one function (`sending.py`) that allows HTTPS to the platform's own host only, never follows a redirect, ignores proxy settings from the environment, and returns our own result type. Apprise is not added.

## Consequences

- No new runtime package for sending; `cryptography` is still added, for encrypting credentials (spec §18.1).
- The SSRF rules are enforced by our code and proven by our tests: hostile URLs at input, and at send time a request to any other host is refused before it is made.
- httpx2 logs every request's full URL at INFO, and a Telegram URL holds the bot token, so the backend holds the `httpx2` and `httpcore2` loggers at WARNING (`core/logging.py`).
- Message formatting per platform (length limits, escaping, splitting) is ours to write, in M5 slice 3.
- §2, §17.7 and §18 still name Apprise; they are updated with `/spec-change`.

## How we will know it was wrong

A platform changes its API in a way that Apprise absorbs and our adapter cannot follow cheaply, or the owner wants platforms beyond the three in FR-15.
