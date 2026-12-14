# NT2W: No Time to Watch

*Too much to watch. Too little time.*

You follow more YouTube channels than you can watch. A few of their new videos matter to you, and you do not want to miss those. But many run for an hour, and the title does not say whether the part you care about is in there.

NT2W keeps up with your channels for you. When one of them posts a video, NT2W transcribes it and summarises it on your own machine, with local models. Then you can:

- **read the summary** in a minute, and decide whether the video deserves your time;
- **search every transcript** for the exact words you care about, across all your channels;
- **jump to the moment:** every line of a transcript, and every search result, opens the video at the second those words are spoken.

You watch what is worth it, and only the part that is.

## What it is

A self-hosted web application for a household, a team or a group of friends: each person follows their own channels, and NT2W tells them on Telegram, Google Chat or Slack when a new summary is ready. Each video is transcribed and summarised once, however many people follow its channel; each person's channels, schedules and notification settings are their own.

It runs with Docker Compose: a Next.js frontend, a FastAPI backend with its workers and scheduler, PostgreSQL and Redis, with Qwen3-ASR for transcription and Ollama for summaries, on a Mac's GPU, an NVIDIA GPU or the CPU. English and Mandarin videos are supported.

## Running it

Quick start, on a Mac or Linux. First install the tools it needs (Docker, git, make, openssl, curl, jq, uv, fnm, Node and pnpm), and check them, as [`GET_STARTED.md`](GET_STARTED.md) says: it walks through every step below, for a Mac and for Ubuntu.

```sh
git clone https://github.com/kuibinlin/nt2w.git nt2w && cd nt2w
make install      # creates .env, with its secrets
# In .env, choose where transcription and summaries run (section 2)
make up
make create-admin ADMIN_USERNAME=<name> ADMIN_EMAIL=<address>
```

Then sign in at http://127.0.0.1:3000, or from a phone on the same network at http://<this machine's address>:3000 (plain HTTP: only on a network you trust). The top of [`.env.example`](.env.example) lists the same steps with the one or two that depend on your choice, and every setting with its default.

[`docs/operations/setup.md`](docs/operations/setup.md) takes an operator from a clean host to a running instance: install, settings, transcription and summaries, the first administrator, HTTPS behind a reverse proxy, monitoring, backups and upgrades. Backups and restores: [`docs/operations/backup-and-restore.md`](docs/operations/backup-and-restore.md).

## Working on it

[`CLAUDE.md`](CLAUDE.md) is the entry point for development: the commands, where each decision is recorded, and how work flows. The product's requirements are in [`NT2W_Production_Spec_v0.5.md`](docs/NT2W_Production_Spec_v0.5.md), the order of work in [`docs/roadmap.md`](docs/roadmap.md).

## Licence

NT2W is licensed under the GNU Affero General Public License, version 3 only ([`LICENSE`](LICENSE), ADR-0022). If you run a modified NT2W for others over a network, you must offer them its source.

It depends on third-party components under their own licences: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) lists them, [`docs/release/licence-review.md`](docs/release/licence-review.md) notes what needs attention when distributing, and [`docs/release/version-manifest.md`](docs/release/version-manifest.md) records the exact versions. Downloading from YouTube is subject to YouTube's terms and to the rights in each video; respecting them is the operator's responsibility.
