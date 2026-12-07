# ADR-0002: API conventions: cursor pagination, problem-details errors, opaque IDs

- **Status:** Accepted
- **Date:** 2026-12-07
- **Decided by:** owner
- **Closes:** OD-07
- **Spec sections affected:** §11

## Context

Spec section 11 says pagination and a consistent error format must be defined before implementation, and gives an illustrative API whose search response already carries `next_cursor`. Every route written from milestone 1 onwards follows whatever is chosen, and so does the web application's generated client (OD-27), so the choice is made once, before the first route.

Two project rules bear on it: a user must learn nothing about other users' data, including counts; and something that exists but is not the user's must look the same as something that does not exist.

## Options considered

| Topic | Chosen | Alternative, and why not |
|---|---|---|
| Pagination | **Cursor.** The response carries an opaque `next_cursor`, absent or null on the last page; order is deterministic with a tie-breaker | Page numbers and offsets: items shift between pages while new videos arrive, and deep offsets are slow on search |
| Errors | **RFC 9457 problem details** (`application/problem+json`), with a stable machine-readable code and, for validation, the fields at fault | A format of our own: one more thing to document, and nothing gained |
| IDs in URLs | **Random UUIDs** for N2Watch's own resources; **YouTube's own IDs** for videos and channels | Sequential integers: they reveal how many accounts, subscriptions and destinations exist, and invite guessing |

## Decision

List endpoints paginate by cursor. Errors are RFC 9457 problem details. Resources N2Watch creates are identified in URLs by random UUIDs, and videos and channels by their validated YouTube IDs.

## Consequences

- The details are written and tested once, in the API conventions slice (roadmap M1, slice 3): the page-size limit, the cursor's contents, the list of error codes, and how a field error is shaped. Later slices reuse them and do not restate them.
- "Not found" and "not yours" return the same response.
- There is no "page 7 of 12" in the interface. Lists load more as the user asks, which fits a feed that ends (design brief).
- The integer `subscription_ids` in the specification's illustrative request become UUIDs.

## How we will know it was wrong

A page that truly needs to jump to an arbitrary position, or a measured cost of UUID keys that an index cannot absorb.
