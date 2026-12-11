# ADR-0025: The deployment host is the owner's Mac for now

- **Status:** Accepted
- **Date:** 2026-12-10
- **Decided by:** owner
- **Closes:** OD-01 (for now; reopened when a server is chosen)
- **Spec sections affected:** §2, §16, §17.9

## Context

The SLOs and the throughput the specification asks for are set from a benchmark on the deployment host (OD-24, ADR-0020), and the host was not chosen (OD-01). The first release is used by the owner and a few people they invite. The owner's Mac already runs the whole stack: PostgreSQL, Redis, the API, the frontend and the workers in Docker, and the transcription worker (WI-023) and the summary model (WI-024) natively on its GPU, which Docker on a Mac cannot reach. Measured there: transcription at about 18× real time on `mps` (WI-023), a summary call in about 10 s (WI-024), and the load of 100 accounts and 5,000 subscriptions on synthetic data (WI-030).

## Options considered

| Option | For | Against |
|---|---|---|
| **This Mac for now** | Already runs everything, measured; no cost; the GPU makes transcription about 20 times faster than in a container | A laptop or desktop, not a server: it sleeps, restarts for updates and is not reachable from outside without more work; the numbers hold only for it |
| A Linux server with an NVIDIA GPU | The kind of host the specification has in mind (§17.9); always on | Not chosen or bought; needs the CUDA image (OD-18), which was never built; nothing can be measured until it exists |
| A Linux server without a GPU | Cheap, always on | Transcription on the CPU ran at about 0.9× real time in a container (WI-017), far below what even one active user needs |

## Decision

The deployment host is the owner's Apple M4 Max Mac (16 cores, 64 GiB of memory, macOS), with the stack in Docker and the transcription worker and the summary model running natively on its GPU. The benchmark is taken on it, and the SLOs set from it are provisional: they hold for this Mac and are set again on any other host.

## Consequences

- The benchmark and the provisional SLOs (roadmap M6 slice 5) can be finished now.
- The SLOs promise nothing for another machine. Moving to a server means running `make load-test` and the transcription and summary measurements there, and setting the SLOs again.
- Availability is the Mac's: while it sleeps or restarts, nothing is checked, transcribed or sent, and the scheduler catches up afterwards (FR-05). No availability SLO is set.
- OD-18 (the CUDA image) stays open: it is needed only if a server with an NVIDIA GPU is chosen.

## How we will know it was wrong

The Mac cannot keep up: the transcription or summary queue grows from day to day (the Admin jobs page), or people the owner invites need NT2W while the Mac is off. Either reopens OD-01 for a server.
