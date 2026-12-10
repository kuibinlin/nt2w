# ADR-0024: The channel quota answers 409, search is counted per account, and without a trusted proxy sign-in and registration are not counted per client

- **Status:** Accepted under delegation, 2026-12-10; confirmed by the owner on 2026-12-10 (pull request #3)
- **Date:** 2026-12-10
- **Decided by:** the agent, under the owner's delegation (WI-029)
- **Closes:** none. Refines ADR-0020, which stands; OD-24 stays decided in part
- **Spec sections affected:** §11, §17.2

## Context

ADR-0020 makes each quota and rate limit a typed setting, names per-client limits on sign-in, registration and search, and says a request over a limit gets `429` with `Retry-After`. Building them (WI-029) showed three places where that wording does not fit. The channel quota is not a rate: waiting never frees a place. The API cannot tell clients apart unless the operator declares a reverse proxy: every request reaches it through the frontend, which adds no `X-Forwarded-For`, so with `NT2W_TRUSTED_PROXY_HOPS=0` (the default) every request has the same address. One counter for everybody would let one stranger lock every user out of signing in (security review). Search needs an account, so the account is a fairer unit than the network address.

## Options considered

| Option | For | Against |
|---|---|---|
| **Refine: quota `409`; search per account; no per-client count without a trusted proxy (chosen)** | Each answer says what helps (remove a channel, wait); no client can lock others out; search is limited at every installation | Without a trusted proxy, sign-in and registration have only their per-username and overall limits |
| Follow ADR-0020 to the letter | No departure to record | A `429` with a `Retry-After` for the quota promises something waiting cannot give; one shared sign-in counter at the default lets one person deny sign-in to all |
| Trust `X-Forwarded-For` by default | Per-client limits on every installation | A client writes its own header and chooses its address, so the limit counts nothing |

## Decision

- Following one channel past `NT2W_CHANNELS_PER_USER` answers `409 channel_limit_reached`, naming the limit; nothing is written.
- Search is counted per signed-in account (`NT2W_SEARCH_ACCOUNT_LIMIT` in `NT2W_SEARCH_ACCOUNT_WINDOW_MINUTES`), after authentication, so a request from someone not signed in is refused with `401` before anything is counted. Past the limit it answers `429 too_many_requests` with `Retry-After`.
- Sign-in and registration are counted per client (`NT2W_SIGN_IN_CLIENT_LIMIT`, `NT2W_REGISTRATION_CLIENT_LIMIT` and their windows) only when `NT2W_TRUSTED_PROXY_HOPS` is 1 or more; the client is the entry that many places from the right of `X-Forwarded-For`, an IPv6 address counted by its /64. With 0 they are not counted per client; the per-username sign-in limit (WI-006) and the overall registration limit still hold, and the API logs a warning at start naming the variable.

Everything else in ADR-0020 holds: limits are settings with defaults, counted in Redis, which may forget them; a Redis that cannot be reached admits the request.

## Consequences

- An instance published on 127.0.0.1 only, or behind a proxy the operator has not declared, has no per-client limit on sign-in and registration. The setup guide must tell an operator behind one reverse proxy to set `NT2W_TRUSTED_PROXY_HOPS=1` (WI-029 Follow-ups).
- Load tests, browser tests and the stack test that search more than the default limit as one account raise `NT2W_SEARCH_ACCOUNT_LIMIT` in their own environment.
- The interface shows the API's message for each refusal: the quota's says to remove a channel; the `429`s say how long to wait.

## How we will know it was wrong

Sign-in is attacked at an installation that cannot declare a proxy: then a limit that does not depend on the client's address is needed. Or users at one address (an office, a school) are refused search or sign-in together behind a declared proxy: then the defaults are raised or the unit changed.
