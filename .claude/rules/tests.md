---
paths:
  - "**/tests/**"
  - "**/*.test.ts"
  - "**/*.test.tsx"
  - "**/*.spec.ts"
  - "frontend/e2e/**"
---

# Tests

Spec: section 13 (acceptance criteria) and section 17.8. Strategy: `docs/process/sdlc.md`.

- **A test proves a requirement.** Each acceptance criterion has at least one test that names it (`AC-14` in the test name or its docstring), and `docs/traceability.md` points to that test.
- **Where a test goes:** in the folder named after the source package it tests (`unit/channels/`, `integration/channels/`). A test of the Compose files, scripts or documents as a whole goes in `repository/`; one feature's part of them stays with that feature. The roots hold only whole-application tests and helpers shared across features.
- **Three levels, each with a job.** Unit tests: pure logic, no network, no database, no models, fast. Integration tests: real PostgreSQL and Redis, because constraints, locking, transactions and streams are the behaviour under test and a mock would hide it. End-to-end tests: a few user journeys through the browser.
- **The outside world is faked at its edge.** YouTube, yt-dlp, speech models, Ollama and chat platforms are replaced by fakes that implement the same protocol. No test in CI downloads a model, calls YouTube or sends a real notification.
- **A fake is compared with the real thing once.** A fake written from reading a library's source proves only that the code agrees with that reading. Before an adapter's work is called done, run the adapter against the real service by hand, with a script in `backend/tests/live/` that says what it checks and stops with a message when it fails; pytest does not collect it and CI never runs it. Run it again when the dependency behind it is upgraded. Keep within the boundaries of `CLAUDE.md` (one test video; a real notification is the owner's to allow), and list what was not run as not verified at hand-over.
- **Test the failure, not only the success.** Wrong user, missing permission, duplicate request, crash in the middle, malformed input, text that looks like a wildcard or an instruction.
- **Do not weaken a test to make it pass.** If a test is wrong, say why and change it deliberately; if the code is wrong, fix the code. Never delete, skip or loosen an assertion silently.
- **No sleeps and no real clocks.** Inject the clock; wait on conditions.
- **A browser check measures the loaded page.** Before measuring (overflow, focus, layout), wait for a visible element of the page's content: after a client-side navigation the network can be idle before the page has asked for anything, so `networkidle` alone passes an empty page.
- **Fixtures hold no secrets and no real personal data.** Sample transcripts are synthetic or from content the project may use. A made-up credential follows a form that `.gitleaks.toml` allows, so that the secret scan does not report it.
- **Tests are deterministic and independent:** any order, any subset, in parallel.
