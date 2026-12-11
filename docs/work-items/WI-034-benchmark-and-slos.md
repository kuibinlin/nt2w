# WI-034: NT2W's speed on the owner's Mac is measured and written down, with provisional SLOs set from it

- **Status:** In progress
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
| C1 | The load test passes on the current code, with no error and no isolation violation, and its results are recorded with the date, the code and the machine | manual (`make load-test`) | Run it; replace the run recorded in `docs/operations/load-test-results.md` |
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

2026-12-11: the owner asked for the benchmark ("if you can do it just go ahead"). Started on `wi-034-benchmark-and-slos`.

## Done checklist

- [ ] Every criterion has a passing test (or a dated manual check), recorded in `docs/traceability.md` for `AC-` criteria
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled

## Evidence

## Follow-ups
