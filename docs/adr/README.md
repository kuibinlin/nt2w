# Architecture decision records

One short file per decision that is hard to reverse or that later work builds on: a technology or library choice, the shape of the data model, a service boundary, a security or privacy behaviour, a policy the specification left open, or a departure from the specification.

- Create one with the `/adr` skill, from `0000-template.md`. The format is a minimal MADR: context, options considered, decision, consequences.
- File name: `NNNN-short-title.md`, numbered in order, never renumbered or reused.
- Status: Proposed → Accepted or Rejected; later, Superseded by ADR-NNNN. Only the owner accepts.
- An accepted ADR is not rewritten. A change of mind is a new ADR that supersedes the old one.
- Decisions not yet made are listed in `../open-decisions.md`, not here. Accepting a default the specification already proposes needs no ADR; it is marked Confirmed there.
- A change that contradicts an accepted ADR is a review finding.

Choices the specification already marks **Confirmed** (section 2: Next.js, FastAPI, SQLAlchemy, PostgreSQL, local accounts, yt-dlp, Qwen3-ASR with the forced aligner, Ollama, Redis as broker family, the three notification platforms) are settled there and do not need an ADR unless they change.

There is no index to maintain: list this folder, and see `../open-decisions.md` for which decision each ADR closed.
