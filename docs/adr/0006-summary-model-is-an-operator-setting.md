# ADR-0006: The summary model is an operator setting with no default, reached through the OpenAI-compatible API with httpx2

- **Status:** Accepted under delegation, 2026-12-08 — owner to confirm
- **Date:** 2026-12-08
- **Decided by:** the agent, under the owner's delegation (WI-012)
- **Closes:** none. OD-12 stays Open for the choice of model, context length and quantisation, which needs a benchmark on the deployment host (OD-01); this records only what the summary stage needed to be built
- **Spec sections affected:** §2 (Summary), §17.5, §18.1 (LLM, API)

## Context

The summary stage (WI-012) talks to a local Ollama through its OpenAI-compatible API (§2, §17.5). The specification leaves the model, its context length and quantisation open until they are measured on the real hardware (OD-12, §16), and allows "OpenAI Python client or HTTPX" as the client (§17.5, §18.1). The code needs a model name, a context length to size its prompts, and an HTTP client now. No model licence was checked: that needs the chosen model, and this machine cannot reach the model's source.

## Options considered

| Option | For | Against |
|---|---|---|
| No default model: the stage refuses to run until `N2WATCH_SUMMARY_MODEL` is set (chosen) | Nothing is presented as chosen that was not measured; the API and other workers start without it | An operator must set it before the first summary |
| A named default model | Works out of the box | Picks a model, a size and a licence nobody has measured or checked (§16, §17.5) |
| httpx2 for the one POST (chosen) | Already locked as the test client (Starlette 1.10 uses it); no new dependency; `MockTransport` tests the request exactly | A few lines of request and reply parsing written by us |
| The openai SDK | Listed in §18.1; handles the protocol | A new runtime dependency with its own dependencies (and httpx, not httpx2) for one call; nothing else needs it |

## Decision

The summary stage reads `N2WATCH_SUMMARY_MODEL` (no default), `N2WATCH_SUMMARY_BASE_URL` (default `http://ollama:11434/v1`, the address §17.5 gives), `N2WATCH_SUMMARY_CONTEXT_TOKENS` (default and minimum 8192, a conservative placeholder that the operator must set to the context the server really gives the model; below it, notes on a long transcript might not fit two to a prompt) and `N2WATCH_SUMMARY_TIMEOUT_SECONDS`. Quantisation is part of the Ollama model tag, so it is not a setting of its own. The adapter calls `POST <base URL>/chat/completions` with httpx2, which moves from the development to the runtime dependencies.

## Consequences

- The model name and context length are part of each summary's configuration key, so changing either makes a new variant instead of silently mixing outputs.
- No external provider can be configured yet: there is no API key setting. Adding one is a setting and a header when an operator needs it; transcripts go only to the configured address (§12, privacy).
- An OpenAI chat completions request has no field for the context length, so the server's own configuration decides it and `N2WATCH_SUMMARY_CONTEXT_TOKENS` must match how the model is served; if it is larger, the server may cut the prompt. The setup guide (M6 slice 7) must say so.
- Still to do under OD-12, in M3 slice 7: choose and pin the model (tag and digest), its context length and quantisation from measurements, and check the weight licence. Models that write their reasoning into the reply (a "thinking" mode) are not handled and would fill the output limit; choose a model or mode that does not.

## How we will know it was wrong

A model that needs request options the OpenAI-compatible API does not carry, a second provider that the one POST cannot serve, or a benchmark showing the placeholder context length wastes most of the model's real context.
