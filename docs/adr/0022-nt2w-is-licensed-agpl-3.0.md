# ADR-0022: NT2W is licensed under the GNU AGPL-3.0

- **Status:** Accepted; confirmed by the owner on 2026-12-10
- **Date:** 2026-12-09
- **Decided by:** owner (2026-12-10), on the agent's recommendation made at the owner's request ("help me choose one that is protecting myself; I am fine to open source everything if I keep the freedom to decide")
- **Closes:** OD-25 for NT2W's own licence; the third-party review is the release-documents work item
- **Spec sections affected:** §16, §18.5

## Context

The owner wants a licence that protects them and keeps their freedom to decide later, and is willing to publish the source. NT2W is a network service: most people would use it through a browser, never receiving a copy. Its runtime includes Redis 8 (offered under AGPLv3 among its licences), FFmpeg (LGPL or GPL depending on the build), yt-dlp (Unlicense), Qwen3-ASR weights (Apache-2.0) and libraries under MIT, BSD and Apache-2.0. This is a reasoned choice, not legal advice.

## Options considered

| Option | For | Against |
|---|---|---|
| **AGPL-3.0** | Anyone who runs a modified NT2W as a service must offer its source, so no one can take it closed; compatible with GPL FFmpeg builds and with Redis's AGPLv3 option; the warranty disclaimer protects the author; as the sole copyright holder the owner can still relicense or dual-license later | Some companies avoid AGPL code; outside contributions would need the contributor's agreement before any relicensing |
| MIT or Apache-2.0 | Widest adoption | Anyone can run a closed, modified copy as a competing service |
| All rights reserved | Full control | Not open source, which the owner is willing to be |

## Decision

NT2W's own code is released under the GNU Affero General Public License, version 3 (SPDX `AGPL-3.0-only`), with a `LICENSE` file at the repository root. The owner keeps the copyright. Third-party components keep their own licences, listed in the third-party notices.

## Consequences

- The owner can relicense or offer a commercial licence later, provided every contributor's code is theirs or contributed under an agreement that allows it; a contributor licence agreement is needed before accepting outside contributions.
- Third-party notices list each dependency, image and model with its licence; the release documents carry them.
- An instance served to others over a network must offer its source to those users (AGPL §13); an unmodified instance meets this by linking to the public repository.

## How we will know it was wrong

A user or partner the owner wants cannot adopt AGPL code: then a permissive or commercial licence is offered alongside, which the copyright position allows.
