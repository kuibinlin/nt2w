# ADR-0027: qwen3:4b-instruct is the default summary model

- **Status:** Accepted; amended by ADR-0028, which makes the model the code's default
- **Date:** 2026-12-11
- **Decided by:** owner
- **Closes:** OD-12
- **Spec sections affected:** §16

## Context

ADR-0006 made the summary model an operator setting, `NT2W_SUMMARY_MODEL`, with no default, and left the choice to a benchmark on the host. The host is the owner's Mac for now (ADR-0025). There, `qwen3:4b-instruct` wrote every summary of WI-024 and WI-034: about 10 s a call on the Mac's GPU (`docs/operations/benchmark.md`), within the 8,192-token context the worker sizes its prompts for, and fitting the 8 GB limit of the `ollama` container once its prompt cache was off (WI-024). No other model was measured. Its licence is the Apache License 2.0: the licence layer in the Ollama registry on 2026-12-10, and `ollama show --license` on the owner's Mac on 2026-12-11.

## Options considered

| Option | For | Against |
|---|---|---|
| A. Name `qwen3:4b-instruct` as the default in the documents and `.env.example`, still set by the operator | The only model measured; Apache-2.0; small enough for the container's limits and for a Mac; a default install still makes no summary jobs for a server it may not run | The operator still has to set one line |
| B. Make it the setting's default in the code | Nothing to set | Every install, including one without a summary server, would start summary jobs that fail and retry |
| C. Keep no default (ADR-0006 as it stands) | Nothing presented as chosen | The operator must choose without guidance, and may pick a model under non-commercial terms |

## Decision

`qwen3:4b-instruct` is NT2W's default summary model: the value the setup guide and `.env.example` give `NT2W_SUMMARY_MODEL`, at the tag's Ollama ID `0edcdef34593` (4.0B parameters, Q4_K_M, weights `sha256:85e4a5b7b8ef0e48af0e8658f5aaab9c2324c76c1641493f4d1e25fce54b18b9`), with the context of 8,192 tokens. The setting keeps no default in the code: summaries run once the operator sets it (ADR-0006).

## Consequences

- An operator copies one line; `docs/dependency-baseline.md` records the ID to compare with `ollama list`, since a registry tag can move.
- Summary quality was not assessed beyond the owner's own use of the summaries, and no second model was compared.
- A larger model, or another under its own licence, stays the operator's choice.

## How we will know it was wrong

Summaries that miss the point or mix languages on real videos, a model of the same size that does better in a side-by-side reading, or the tag changing its licence.
