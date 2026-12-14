# Get started

From a fresh machine to NT2W running and signed in to, on a Mac or on Ubuntu. Install the tools in step 1 and check them in step 2 before you run `make install`: when every check passes, `make install` and `make up` work.

For a server that other people will use (HTTPS, alerts, backups, upgrades), carry on with [`docs/operations/setup.md`](docs/operations/setup.md) afterwards.

## 1. Install the tools, once

The Mac commands use Homebrew (https://brew.sh). On Ubuntu, run them as your own user, not as root.

| Tool | Why | On a Mac | On Ubuntu |
|---|---|---|---|
| **Docker** with **Compose v2** | Runs NT2W: the database, the web application, its workers | Docker Desktop or Rancher Desktop | Docker Engine and its compose plugin, from Docker's apt repository (https://docs.docker.com/engine/install/ubuntu/), not the snap. Then `sudo usermod -aG docker $USER` and log out and in again, so that `docker` works without `sudo` |
| **git**, **make**, **openssl**, **curl**, **jq** | Clone the code; run the `make` commands; create the secrets in `.env` | `xcode-select --install` gives git and make; macOS has the rest (`brew install jq` if `jq --version` fails) | `sudo apt update && sudo apt install git openssl curl jq unzip make` (fnm's installer needs `unzip`) |
| **uv** | Installs the backend's Python and its packages | `brew install uv` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| **fnm**, then **Node** and **pnpm** through it | Installs the web application's packages | `brew install fnm` | `curl -fsSL https://fnm.vercel.app/install \| bash` |

Then let fnm switch Node by folder, and open a **new terminal** so that every tool above is on your `PATH`:

```sh
# On a Mac (zsh)
echo 'eval "$(fnm env --use-on-cd --shell zsh)"' >> ~/.zshrc
# On Ubuntu (bash)
echo 'eval "$(fnm env --use-on-cd --shell bash)"' >> ~/.bashrc
```

Get the code, and install the Node and pnpm versions it pins (Node from `frontend/.node-version`, pnpm from `frontend/package.json`):

```sh
git clone https://github.com/kuibinlin/nt2w.git nt2w
cd nt2w/frontend
fnm install && fnm use
npm install --global pnpm@12.26.0
cd ..
```

Run everything from here on in the `nt2w` folder.

**Only for some ways of running transcription** (step 3 explains the choices):

- **Choice B, natively on a Mac's GPU:** FFmpeg (`brew install ffmpeg`), and the Ollama app (https://ollama.com/download) unless the summary model runs in a container (choice B's second variant in `.env.example`).
- **Choice C, on Ubuntu with an NVIDIA GPU:** NVIDIA's driver and the NVIDIA Container Toolkit, as [`docs/operations/setup.md`](docs/operations/setup.md), section 4, says. Nothing else: no CUDA install is needed, the image carries it.

## 2. Check them

From the `nt2w` folder, in a new terminal. Each line should print what its comment says, and no error.

```sh
docker info --format '{{.ServerVersion}}'   # a version number: Docker is running and you may use it
docker compose version                      # Docker Compose version v2 or later
git --version && make --version | head -1   # a version of each
openssl version && curl --version | head -1 # a version of each
jq --version                                # jq-1.something
uv --version                                # uv 0.something
cd frontend && node --version && pnpm --version && cd ..   # v26.14.0, then 12.26.0
```

With choice B, also:

```sh
ffmpeg -version | head -1   # ffmpeg version ...
ollama --version            # a version (not needed if the summary model runs in a container)
```

With choice C, also:

```sh
docker run --rm --gpus all ubuntu nvidia-smi   # your GPU, and a CUDA version of 13.2 or later
```

If one fails, step 6 has the usual causes. Fix it before going on.

## 3. Install, and choose where transcription runs

```sh
make install
```

It installs the locked packages, sets the repository's git hooks, and writes a short `.env` with random passwords and keys. It never overwrites an existing `.env`. `.env` holds secrets: never commit, share or paste it.

Then choose where transcription and summaries run. Copy the line or lines of **one** choice from section 2 of [`.env.example`](.env.example) into `.env`:

| Choice | Where | For |
|---|---|---|
| **A** | Everything in containers, on the CPU | Trying NT2W anywhere. Slow, and Docker must be allowed enough memory: the transcription worker peaks near 12 GB, and the summary model needs a few GB more (on a Mac, in Docker's settings) |
| **B** | Natively on a Mac's GPU | A Mac with Apple silicon: many times faster than A |
| **C** | In containers, on an NVIDIA GPU | Ubuntu with an NVIDIA GPU |

To look around first, choose nothing: NT2W then signs people in, follows channels and finds videos, which wait to be transcribed until you choose.

`make install` also writes `NT2W_LAN_ACCESS=true`, so phones and laptops on your network can open NT2W over plain HTTP. On a server with a public address, or a laptop that joins other networks, set it to `false` in `.env` now ([ADR-0029](docs/adr/0029-a-new-install-is-reachable-on-the-local-network.md)).

## 4. Start

```sh
make up
```

The first time takes several minutes: it builds the images. It ends when every service is healthy.

When the summary model runs in a container (choices A and C, and choice B's second variant), download it once, **before anyone follows a channel** (a summary that finds it missing waits up to an hour to try again):

```sh
docker compose exec ollama ollama pull qwen3:4b-instruct
```

When it runs natively on a Mac (`compose.native-summary-model.yaml` in `COMPOSE_FILE`), `make up` downloads it for you.

## 5. The first administrator, and the key to back up

```sh
make create-admin ADMIN_USERNAME=<name> ADMIN_EMAIL=<address>
```

It asks for the password. Then sign in at http://127.0.0.1:3000, or from another device on your network at `http://<this machine's address>:3000` (`ipconfig getifaddr en0` on a Mac, `hostname -I` on Ubuntu, shows the address).

Back up the notification key once, somewhere apart from the database backups (it asks for a passphrase):

```sh
make backup-key KEY_BACKUP=<file somewhere safe>
```

The first video takes longer than the others: it downloads the speech models, about 3.5 GB.

## 6. If a check or a step fails

| What you see | What to do |
|---|---|
| `command not found` for a tool you just installed | Open a new terminal: installers add the tool to your `PATH` for new shells only |
| `Cannot connect to the Docker daemon` | Start Docker Desktop or Rancher Desktop; on Ubuntu, `sudo systemctl start docker` |
| `permission denied` from `docker` on Ubuntu | `sudo usermod -aG docker $USER`, then log out and in again |
| `node --version` in `frontend` is not v26.14.0 | The `eval "$(fnm env ...)"` line is missing from your shell's file, or the terminal is older than it; then `cd frontend && fnm install` |
| `pnpm --version` fails or is not 12.26.0 | `cd frontend && npm install --global pnpm@12.26.0` again. npm may warn that it skipped pnpm's install scripts (`allow-scripts`): if `pnpm --version` then prints 12.26.0, ignore it |
| `make install`, or `make up` while it builds, stops with a network or DNS error | Check the machine's internet connection. If only `make up` fails this way on a Mac, restart Docker Desktop or Rancher Desktop: the virtual machine Docker runs in sometimes loses its DNS, and a restart brings it back. Then run the command again |
| `make up` stops with `NT2W_LAN_ACCESS is "<value>" in .env` or `NT2W_LAN_ACCESS is true, but NT2W_TRUSTED_PROXY_HOPS is ...` | Set `NT2W_LAN_ACCESS` in `.env` to `true` or `false`; behind a reverse proxy it must be `false`. (The line `NT2W_LAN_ACCESS is true: NT2W answers on every address ...` is not an error: `make up` prints it at every start with the switch on) |
| A service is `unhealthy` | `docker compose ps` names it; `docker compose logs --tail 50 <service>` says why |
| `make up` or a check fails in another way | [`docs/operations/setup.md`](docs/operations/setup.md) covers each part in more detail |

Ignore pnpm's or npm's "Update available" notices: NT2W pins its versions, so every install gets the same packages.

## If you will change the code

Commits must come from a GitHub noreply address, or the commit hook refuses them. Once, after cloning:

```sh
git config user.email <id>+<name>@users.noreply.github.com
```

[`CLAUDE.md`](CLAUDE.md) has the commands for checks and tests, and how work flows.
