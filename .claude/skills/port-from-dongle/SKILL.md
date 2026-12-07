---
name: port-from-dongle
description: Bring proven code and tests from the owner's Dongle project into N2Watch correctly, for the download, audio chunking, Qwen3-ASR recognition, forced alignment, sentence and segment building and transcription-worker parts. Use this whenever work touches transcription, timestamps, alignment, chunking, yt-dlp download checks or worker heartbeat and shutdown behaviour, whenever the user mentions Dongle or "how did we do it before", and before writing any of that logic from scratch.
argument-hint: "[what to port, e.g. chunking, alignment, download checks]"
---

# Porting from Dongle

Dongle already runs YouTube audio → Qwen3-ASR → forced aligner → timed sentences, with unit tests. Section 19 of the specification records what worked there. Porting that code is faster and safer than rewriting it, provided three things are respected: N2Watch keeps its own stack, N2Watch also handles English, and N2Watch stores integer milliseconds.

To port: $ARGUMENTS

## Where Dongle is

A separate repository, normally next to this one at `../dongle`. It is read-only reference material: never edit it, never run its services, never read its `.env`. If it is not there, ask the owner for the path.

Use the `dongle-researcher` agent to read it and answer specific questions; it keeps Dongle's files out of the main context.

## Steps

1. **Find the source** with the map in spec section 19.13, and read the matching part of section 19 (19.3 chunking, 19.4 recognition, 19.5 alignment, 19.6 reconciliation and segments, 19.8 download, 19.9 worker behaviour).
2. **Port the tests first.** Dongle's pipeline tests use fake models and synthetic audio, so they run anywhere. Bring them across, adapt names and units, and watch them fail before the code arrives. Section 19.12 lists what they cover.
3. **Port the code**, keeping its structure where it is already pure (no web, database or queue imports).
4. **Adapt, deliberately:**
   - seconds → integer milliseconds at the storage boundary, with the ordering checks of section 19.6;
   - Chinese-only rules → the English and mixed-language rules of section 19.7 (chunk joining, the full-stop rule, maximum segment length, per-chunk language). These have never run anywhere, so each needs new tests, and real-audio checks before release;
   - Dongle's names (`lesson`, `sentence`) → N2Watch's (`transcript`, `segment`);
   - behaviour Dongle lacks and N2Watch requires: store the truncated flag, record model revisions, the degraded-result policy (section 19.11).
5. **Write down what was ported** in the work item: which Dongle files, at which commit, and every intended difference in behaviour.

## What not to bring across

- Dongle's PostgreSQL-only job queue. N2Watch uses Taskiq and Redis with PostgreSQL as the authority (spec section 17.3). The worker behaviours in section 19.9 carry over; the queue code does not.
- Pinyin, word splitting, translation, "Ask AI", anonymous access and per-IP rate limits.
- Forcing the language to Chinese, or refusing other languages.
- Dongle's dependency versions as if they were N2Watch's. Versions go through the `dependency` skill, and the ASR loading route is ADR-0001 (transformers-native, as Dongle).

## Status of what you are porting

Section 19 labels each item: proven in Dongle, adaptation (designed, not yet run) or not validated. Carry that honesty forward: do not describe an adaptation as proven until N2Watch's own tests and real-audio checks say so.
