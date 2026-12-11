# ADR-0006: The summary model is an operator setting with no default, reached through the OpenAI-compatible API with httpx2; a summary is kept per model, context, prompt revision and transcript

- **Status:** Accepted under delegation, 2026-12-08; confirmed by the owner on 2026-12-11. The model it left to choose is chosen in ADR-0027, and is the default since ADR-0028
- **Date:** 2026-12-08
- **Decided by:** the agent, under the owner's delegation (WI-012)
- **Closes:** none. OD-12 stays Open for the choice of model, context length and quantisation, which needs a benchmark on the deployment host (OD-01); this records only what the summary stage needed to be built
- **Spec sections affected:** §2 (Summary), §10 (summaries), §17.5, §18.1 (LLM, API)

## Context

The summary stage (WI-012) talks to a local Ollama through its OpenAI-compatible API (§2, §17.5). The specification leaves the model, its context length and quantisation open until they are measured on the real hardware (OD-12, §16), and allows "OpenAI Python client or HTTPX" as the client (§17.5, §18.1). §17.5 also asks for summaries to be cached per "video/transcript version, language, model and prompt configuration hash" and for a configurable prompt revision; §10 gives the summaries table a `status`. The code needs a model name, a context length to size its prompts, and an HTTP client now. No model licence was checked: that needs the chosen model, and this machine cannot reach the model's source.

## Options considered

| Option | For | Against |
|---|---|---|
| No default model: the stage refuses to run until `NT2W_SUMMARY_MODEL` is set (chosen) | Nothing is presented as chosen that was not measured; the API and other workers start without it | An operator must set it before the first summary |
| A named default model | Works out of the box | Picks a model, a size and a licence nobody has measured or checked (§16, §17.5) |
| httpx2 for the one POST (chosen) | Already locked as the test client (Starlette 1.10 uses it); no new dependency; `MockTransport` tests the request exactly | A few lines of request and reply parsing written by us |
| The openai SDK | Listed in §18.1; handles the protocol | A new runtime dependency with its own dependencies (and httpx, not httpx2) for one call; nothing else needs it |
| A readable configuration key with a digest of the transcript's text; no `status` column; the prompt revision a code constant (chosen) | The key says which model and prompts made a summary, and a summary of a replaced transcript, even one stored late, is never reused; a row exists only when complete, so a status would hold one value; prompts live in code, so only code can change their revision | A summary of an old transcript stays as a row until reprocessing or retention deletes it |
| A hash of the whole configuration; a `status` column; a prompt revision setting | Matches §17.5 and §10 word for word | An opaque key; progress and errors are already the job's (WI-008); an operator who sets the revision without changing the prompts makes duplicate summaries |

## Decision

The summary stage reads `NT2W_SUMMARY_MODEL` (no default), `NT2W_SUMMARY_BASE_URL` (default `http://ollama:11434/v1`, the address §17.5 gives), `NT2W_SUMMARY_CONTEXT_TOKENS` (default and minimum 8192, a conservative placeholder that the operator must set to the context the server really gives the model; below it, notes on a long transcript might not fit two to a prompt) and `NT2W_SUMMARY_TIMEOUT_SECONDS`. Quantisation is part of the Ollama model tag, so it is not a setting of its own. The adapter calls `POST <base URL>/chat/completions` with httpx2, which moves from the development to the runtime dependencies.

A summary is stored once per video, language and configuration key, `model=<name>;prompt=<revision>;context=<tokens>;transcript=<first 16 hex digits of the SHA-256 of the segment texts>`. The digest is the transcript version of §17.5: a transcript has no version number, and its text is what the summary depends on. `PROMPT_REVISION` is a constant beside the prompts, raised whenever anything else that shapes a summary changes in code. The table has no `status`: a row is a complete summary, and the summary job holds progress, attempts and errors. The service stores a summary in the caller's transaction, so that the summary job commits it together with its fenced completion and the next stage's event (§17.3).

## Consequences

- The model name and context length are part of each summary's configuration key, so changing either makes a new variant instead of silently mixing outputs.
- No external provider can be configured yet: there is no API key setting. Adding one is a setting and a header when an operator needs it; transcripts go only to the configured address (§12, privacy).
- An OpenAI chat completions request has no field for the context length, so the server's own configuration decides it and `NT2W_SUMMARY_CONTEXT_TOKENS` must match how the model is served; if it is larger, the server may cut the prompt. The setup guide (M6 slice 7) must say so.
- Still to do under OD-12, in M3 slice 7: choose and pin the model (tag and digest), its context length and quantisation from measurements, and check the weight licence. Models that write their reasoning into the reply (a "thinking" mode) are not handled and would fill the output limit; choose a model or mode that does not.

## How we will know it was wrong

A model that needs request options the OpenAI-compatible API does not carry, a second provider that the one POST cannot serve, or a benchmark showing the placeholder context length wastes most of the model's real context.
