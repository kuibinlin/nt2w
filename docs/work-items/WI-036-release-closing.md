# WI-036: M6 closes: the owner's last decisions recorded and the exit gate checked

- **Status:** Done
- **Milestone:** M6
- **Requirements:** §16, §17.3, §17.8
- **Spec sections:** §16
- **Depends on:** WI-034, WI-035 · decisions OD-03, OD-12, OD-24 (the owner's answers, 2026-12-11)

## Outcome

The owner can tag a release: every decision the first release needs is taken, every row of `docs/traceability.md` has evidence, and the documents name the default summary model an operator sets.

## In scope

- The owner's answers of 2026-12-11: the SLOs of WI-034 confirmed (OD-24); 0.6B kept as the speech model's default (OD-03); `qwen3:4b-instruct` as the default summary model (OD-12, ADR-0027), pinned by its Ollama ID in the baseline, named in `.env.example`, the setup guide, the version manifest, the notices and the licence review.
- The lease-renewal gate row, with the long job of the benchmark.
- WI-035 marked Done after its merge.
- The M6 exit-gate check.

## Out of scope

- Making the summary model the setting's default in the code: a default install would then start summary jobs for a server it may not run (ADR-0027, option B).
- The release tag itself: the owner's.
- WI-033 (polish) and watching people use NT2W.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | No decision in `docs/open-decisions.md` is Open | manual | Every row's status read |
| C2 | Every row of `docs/traceability.md` has evidence | manual | Every row's evidence cell read; `make criteria` |
| C3 | The documents agree on the default summary model | manual | `make version-manifest` and `make third-party-notices` regenerated; `make check` (the manifest is current, and every file the setup guide names exists) |

## Evidence

- **C1** (2026-12-11): 35 rows, each Decided or Confirmed. Twelve decided under the owner's delegation still say they wait for the owner's confirmation: OD-06, OD-09, OD-10, OD-13, OD-14, OD-15, OD-16, OD-19, OD-20, OD-21, OD-22, OD-35. They are built and in use; none is Open.
- **C2** (2026-12-11): 51 rows, the 33 criteria and the 18 gate checks, each with evidence; `make criteria`: only AC-09 has no test naming it, and it is checked by hand in both languages (WI-017, WI-034). The lease-renewal row gained the hardware run: the benchmark's Mandarin job, 147 s against the 120 s default lease, succeeded at attempt 1 on one worker (`.local/transcription-worker.log`).
- **C3** (2026-12-11): `make version-manifest` and `make third-party-notices` regenerated; both name `qwen3:4b-instruct` from `.env.example`, and both stop with a message when that line is missing (tried by blanking it). `make check` passes (below).
- **Review** (change-reviewer): nine findings, all fixed. Stale "provisional" wording about the SLOs in the traceability, roadmap, load-test results and OD-24; the licence review's conclusion still calling the summary model an open question; ADR-0027 claiming summary quality was judged, which nothing records (reworded: not assessed beyond the owner's use); comments in `settings.py` and `test_settings.py` saying no model is chosen; the manifest's reading of the commented line, now a named helper that fails when it is missing, and the notices reading the same line instead of naming the model twice; the setup guide's "benchmark still to be done"; the licence check's method and dates; this evidence for C3; and `.env.example`'s wording.
- **The model's pin:** `ollama list` on the owner's Mac: `qwen3:4b-instruct`, ID `0edcdef34593`, 2.5 GB; `ollama show`: 4.0B parameters, Q4_K_M; `ollama show --license`: the Apache License 2.0; the weights layer's digest from the local manifest.
- **Exit gate of M6** (`docs/roadmap.md`): met, with the full suite green on main (PR #9's CI, 2026-12-11).

## Follow-ups

- The owner confirms, or revisits, the twelve decisions taken under delegation. On 2026-12-11 the owner confirmed all twelve as built; OD-13 keeps the current rule (the language heard over the most audio).
- A flaky test, found by `make check` on 2026-12-11 (passed 8 runs of 8 afterwards): `tests/integration/backups/test_notification_key_backup.py::test_c6_a_wrong_passphrase_leaves_the_env_file_as_it_was` expects "could not be decrypted", but about one wrong passphrase in 256 decrypts with valid padding by chance and `scripts/notification-key.sh` then says "does not hold a notification key" instead. The file is left unchanged either way. A fix: one message for both, naming a wrong passphrase. Its own fix, with the backup script's reviewer. Fixed 2026-12-13 that way (branch `fix-key-backup-wrong-passphrase`), with a test that decrypts to no key every time.
