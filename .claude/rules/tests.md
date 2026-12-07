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
- **Three levels, each with a job.** Unit tests: pure logic, no network, no database, no models, fast. Integration tests: real PostgreSQL and Redis, because constraints, locking, transactions and streams are the behaviour under test and a mock would hide it. End-to-end tests: a few user journeys through the browser.
- **The outside world is faked at its edge.** YouTube, yt-dlp, speech models, Ollama and chat platforms are replaced by fakes that implement the same protocol. No test in CI downloads a model, calls YouTube or sends a real notification.
- **Test the failure, not only the success.** Wrong user, missing permission, duplicate request, crash in the middle, malformed input, text that looks like a wildcard or an instruction.
- **Do not weaken a test to make it pass.** If a test is wrong, say why and change it deliberately; if the code is wrong, fix the code. Never delete, skip or loosen an assertion silently.
- **No sleeps and no real clocks.** Inject the clock; wait on conditions.
- **Fixtures hold no secrets and no real personal data.** Sample transcripts are synthetic or from content the project may use.
- **Tests are deterministic and independent:** any order, any subset, in parallel.
