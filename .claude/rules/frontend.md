---
paths:
  - "web/**"
---

# Web application rules (Next.js App Router, TypeScript, shadcn/ui, Tailwind)

Spec: sections 11 and 17.1. General style is in `code-style.md`; what the interface must feel like is in `ui-ux.md` and `docs/ux/design-brief.md`. This file is how the frontend code is put together.

## Shape

- **Routes are thin.** A file under `app/` composes a page from feature components and little else.
- **Features hold the substance.** One folder per feature (feed, video, search, channels, schedule, notifications, settings, admin), each with its components, hooks, API calls and types. Shared, product-agnostic pieces live in the shared UI and lib folders.
- **One direction of imports:** shared → features → app. A feature does not import from another feature; what two features need moves to shared.
- **Configuration in one place.** Environment values are read and checked in one typed module; visual constants are design tokens; nothing else holds a bare URL, limit or colour.
- The exact folder layout is set by the walking-skeleton work item.

## Components and state

- Server Components by default. Add `'use client'` only to the interactive leaf that needs it, and pass it only the fields it uses.
- A component does one thing and its props say what it needs. Split a component when it has two jobs, not when it reaches a line count.
- Derive values during render. Keep state minimal and in one place; do not copy props or server data into state.
- An Effect is for synchronising with something outside React. Responding to a user action belongs in the event handler; resetting state belongs to a `key`.
- Server data goes through the data-fetching layer chosen for the project; forms through the chosen form and validation libraries. Do not hand-roll a second way.

## Types and the API

- **The API owns the rules.** The web application never talks to PostgreSQL or Redis and never repeats authorisation or business logic.
- **One source for wire types.** Request and response types come from the API's schema by the method the project chooses (open decision OD-27); until then keep them in one file per feature, named after the endpoint, so they are easy to replace.
- `unknown` in preference to `any`; a type assertion (`as`, `!`) needs an obvious reason.
- Named exports everywhere except where Next.js requires a default (`page`, `layout`).

## Safety

- **Same origin.** Pages and API share one origin so that the session cookie works without CORS. No session token in browser storage.
- **Private data is not cached across users.**
- **Untrusted text.** Titles, transcripts, summaries and search snippets are rendered as text. Highlighting is built from match offsets as text nodes inside `<mark>`, never by injecting HTML (FR-13).

## Tests

Component and hook tests with Vitest and Testing Library, written from the user's point of view (roles and visible text, not implementation details). A few journeys with Playwright. Every page that shows user data has a signed-out test and a wrong-user test.
