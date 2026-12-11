# WI-034: NT2W's speed on the owner's Mac is measured and written down, with provisional SLOs set from it

- **Status:** In review
- **Milestone:** M6 (slice 5, "Load and benchmark": the benchmark and the SLOs)
- **Requirements:** §12 (measurable SLOs), §16 (benchmark on the deployment host), §17.8, §17.9; OD-24's open part
- **Spec sections:** §12, §16, §17.8, §17.9; ADR-0020, ADR-0025
- **Depends on:** WI-023, WI-024, WI-030 · OD-01 Decided (ADR-0025), OD-24 Decided in part (ADR-0020)

## Outcome

An operator can read, in one page, how fast NT2W is on the host it runs on (transcription, summaries, the whole way from a video being found to its summary, requests and the queue), measured and dated, and which service levels it promises there. The same page says how to measure again on another host.

## In scope

- **The host, recorded:** ADR-0025 closes OD-01 for now.
- **A fresh `make load-test`** on the current code: WI-032 added a subquery to the library's lists, and the load test's run of 2026-12-09 predates it.
- **The pipeline as it ran on the host:** each real video's wait, download and transcription time, summary time and time from being found to its summary, read from the jobs table. A command prints them, so that the measurement can be repeated on another host.
- **One page, `docs/operations/benchmark.md`:** every measurement on this Mac with its date and source (WI-023's transcription, WI-024's summary calls, the jobs table, the load test), what this Mac can carry against the capacity model of §17.9, and the provisional SLOs.
- **The SLOs, provisional:** set from the measurements with room to spare, for this Mac only (ADR-0025), under the owner's delegation, to be confirmed. OD-24 is closed when the owner confirms them.

## Out of scope

- **New downloads from YouTube:** the measurements come from videos the owner's stack already processed. The owner's Mandarin check (AC-09) adds a Mandarin run.
- **Tuning** (more transcription workers, the dispatcher's batch, PostgreSQL's limits): Follow-ups, if a measurement asks for it.
- **An availability SLO:** the Mac sleeps and restarts (ADR-0025).
- **Another host:** the benchmark is repeated there when one is chosen.

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | The load test passes on the current code, with no error and no isolation violation, and its results are recorded with the date, the code and the machine | manual (`make load-test`) | Run it; record it in `docs/operations/benchmark.md`, with a pointer from `load-test-results.md` |
| C2 | Each real video's times on the host can be printed by one command, with no title, transcript or personal data in the output | manual | `make pipeline-timings` against the running stack; read the output |
| C3 | `docs/operations/benchmark.md` gives every figure with its date and source, and says what was not measured | review | Read against the sources |
| C4 | Each SLO is met by the measurement it comes from, with room to spare, and names how it is measured | review | Each SLO against its row in the benchmark |
| C5 | Specification, open decisions, roadmap and traceability agree with the benchmark | review | `/spec-change`; OD-01 and OD-24 rows; the roadmap's slice 5; the load-test gate row |

## Approach

- No new machinery: the load test exists (WI-030), and the jobs table already records when each job was queued, claimed and finished. The pipeline figures are one read-only query over it, kept as a script.
- SLOs are written so that each can be checked again with the same command: the load test for requests and the queue, the pipeline timings for transcription and summaries.

## Steps

1. ADR-0025 (OD-01). Done.
2. Run `make load-test`; record the run.
3. Write the pipeline-timings command; run it against the owner's stack.
4. Write `docs/operations/benchmark.md` with the SLOs.
5. Update the specification and the registers.
6. `/done-check`.

## Progress

2026-12-11: the owner asked for the benchmark ("if you can do it just go ahead"). Built on `wi-034-benchmark-and-slos`. Surprise: the same Mac served about a third fewer requests than on 2026-12-09, for old and new code alike; the cause was not found, so the SLOs are set from the slower day. The pipeline figures needed no new download: the owner's stack had processed eight videos, one of them a 33-minute Mandarin video.

## Done checklist

- [x] Every criterion has a passing test (or a dated manual check), recorded in `docs/traceability.md` for `AC-` criteria
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled

## Evidence

- **C1 (2026-12-11).** `make load-test`, 02:23 to 02:37 UTC, on `972f482`: every check passed; 79.7, 77.7 and 74.3 requests a second at 10, 50 and 100 clients; no error; 173,525 videos checked and 1,200 probes, 0 isolation violations; the burst of 5,000 jobs published within 55.3 s. To tell the code from the machine, the same test on the code before WI-032 (`5675355`, in a worktree, straight after): 69.8, 75.0 and 72.6 a second, 0 violations. Seeding took 509 s and 495 s, against 311 s on 2026-12-09.
- **C2 (2026-12-11).** `make pipeline-timings` against the owner's running stack printed eight videos (date, language, model, lengths and seconds; no title, transcript or account), as in `docs/operations/benchmark.md`.
- **C3, C4.** `docs/operations/benchmark.md`: each figure with its date and source (the jobs table, WI-023, WI-024, the load test); "Not measured" lists what is missing; each SLO S1 to S7 names its measurement and the command that checks it. S7 for an hour-long video is stated as partly an estimate.
- **C5.** ADR-0025 closes OD-01; the spec's §2, §16, §17.9 and revision history (`31abaaa`); OD-24's row; the roadmap's slice 5; the load-test gate row in `docs/traceability.md`; CLAUDE.md's state line and commands.

- **Checks (2026-12-11).** `make check`: backend 1647 passed, frontend 252 passed; format, lint, types and API types clean. After the review's fixes (documents and the SQL only): `make format-check` clean, `make pipeline-timings` prints the same eight rows.
- **Review (change-reviewer, 2026-12-11).** Every figure checked against its source, with no invented number; `make pipeline-timings` re-run, identical. Seven findings, all fixed in `5cefba5`: the benchmark gate row in `docs/traceability.md` still said "not yet"; the page called the day-to-day drop a property of the Mac, where the cause was not found (now stated, with the one known difference: the owner's stack ran beside the test); S6 rested on one video but started at 10 minutes (now 30, where it was measured); the SQL could repeat a video with a second summary job or summary (now one row per job); S1 named the video page, timed only as a `404`; the Mandarin video's 162 s wait was unexplained (the worker's log shows a worker restart, and gives its download, 13.6 s, and its transcription alone, about 16×); small wording.

## Follow-ups

- **The owner confirms the SLOs** (OD-24 closes then).
- **AC-09, Mandarin (2026-12-11, the owner):** in the Mandarin video of the benchmark, a time near the start of the Timestamped tab played on YouTube at the words shown; recorded in `docs/traceability.md`.
- **Measure what is missing** when it happens on its own: an hour-long video from found to summary, and transcription and a summary at once on the GPU.
