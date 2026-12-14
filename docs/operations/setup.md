# Setting up NT2W

From a clean host to a running NT2W that people reach over HTTPS, that tells someone when it is in trouble, and whose data is backed up (spec §12, §17.8, §18.5). Run every command from the repository's folder on the host. `make help` lists them all.

## 1. What the host needs

- **Docker** with **Compose v2** (`docker compose`, not `docker-compose`).
  - On a Mac: Docker Desktop or Rancher Desktop.
  - On Ubuntu: Docker Engine and its compose plugin, from Docker's apt repository (https://docs.docker.com/engine/install/ubuntu/). Docker Engine starts at boot, so the stack comes back after a restart (every long-running service has `restart: unless-stopped`). To run `docker` without `sudo`: `sudo usermod -aG docker $USER`, then log in again.
- **git**, **make**, **openssl**, **curl** and **jq**.
  - On a Mac: `xcode-select --install` gives git and make; macOS has openssl (LibreSSL serves), curl and, on recent versions, jq (`brew install jq` otherwise).
  - On Ubuntu: `sudo apt install git openssl curl jq unzip make` (fnm's installer needs unzip).
- **uv**, which also fetches the Python the backend needs.
  - On a Mac: `brew install uv`.
  - On Ubuntu: `curl -LsSf https://astral.sh/uv/install.sh | sh`.
- **fnm**, and **Node** and **pnpm** through it. `make install` runs the frontend's tools with the Node version in `frontend/.node-version`, which must be installed first:

  ```sh
  # On a Mac
  brew install fnm
  echo 'eval "$(fnm env --use-on-cd --shell zsh)"' >> ~/.zshrc
  # On Ubuntu
  curl -fsSL https://fnm.vercel.app/install | bash
  echo 'eval "$(fnm env --use-on-cd --shell bash)"' >> ~/.bashrc
  # Then, in a new terminal, from the repository's folder
  cd frontend && fnm install && npm install --global pnpm@12.26.0 && cd ..
  ```

  `make install` uses uv and pnpm for the backend's and frontend's locked environments; the native transcription worker on a Mac runs from uv's. Versions: `docs/dependency-baseline.md` and `docs/release/version-manifest.md`.
- **Only for transcription and summaries natively on a Mac** (choice B in `.env.example`, section 2): **FFmpeg** (`brew install ffmpeg`) and the **Ollama** app (https://ollama.com/download). The other choices, and every choice on Ubuntu, run both in containers and need neither on the host. With an NVIDIA GPU (choice C), the host needs NVIDIA's driver and the NVIDIA Container Toolkit.
- **Memory and disk**: up to about 4 GB of memory for the default stack (the sum of its services' limits in `compose.yaml`). The transcription worker needs about 12 GB more while it runs (16 GB is its default limit), and the summary model what its size asks for. Models take a few GB of disk; backups grow with the library. Measured figures: `docs/operations/load-test-results.md` and, for the owner's Mac, `docs/operations/benchmark.md`. Measure again on another host.
- A **domain name** and a **reverse proxy** that terminates TLS (section 6), when anyone but this machine's own user will use NT2W.

## 2. Install

1. Clone the repository and install:

   ```sh
   git clone <repository address> nt2w
   cd nt2w
   make install
   ```

   `make install` installs the locked dependencies, sets the repository's git hooks, and writes a short `.env`, readable by you only: random PostgreSQL and Redis passwords, a random notification key, `NT2W_SESSION_COOKIE_SECURE=false` for plain HTTP, and `NT2W_LAN_ACCESS=true`, which lets other devices on your network open NT2W over plain HTTP. On a server with a public address, or a laptop that joins other networks, set it to `false` in `.env` before the first `make up`: "your network" is then wider than a network you trust (section 6). It never overwrites an existing `.env`. `.env` holds secrets: never commit, share or paste it.

2. Back up the notification key, once, somewhere apart from the database's backups (section 9):

   ```sh
   make backup-key KEY_BACKUP=/path/apart/from/the/dumps/nt2w-notification-key.enc
   ```

## 3. Settings

`.env.example` lists every setting, commented out, with its default and one line on what it does. To change one, copy its line into `.env`, remove the `# `, change the value, and run `make up` again. Keep only what you change in `.env`: a setting left out takes a later release's default when that improves. `make up` warns about any name in `.env` that is not a setting, such as a misspelt or lowercase one. A wrong value stops the service at start with a message that names the setting (`docker compose logs <service>`).

Set these before anyone else uses the instance:

| Setting | Why |
|---|---|
| `NT2W_SESSION_COOKIE_SECURE=true` | `make install` writes `false`, for plain HTTP. Over HTTPS it must be `true`, or the session cookie could be sent unencrypted |
| `NT2W_LAN_ACCESS=false` | `make install` writes `true`, so that other devices on a network you trust can open NT2W over plain HTTP (ADR-0029). Behind a reverse proxy with HTTPS it must be `false`, or anyone on the network could go around the proxy (section 6); `make up` refuses `true` while `NT2W_TRUSTED_PROXY_HOPS` is above 0 |
| `NT2W_PUBLIC_URL` | The address at which users reach NT2W, such as `https://nt2w.example.org`. Notifications then link to the video's page here, and alerts to the Admin jobs page. Without it, notifications link to YouTube only |
| `NT2W_TRUSTED_PROXY_HOPS=1` | Behind one reverse proxy (section 6). With `0`, the default, every request seems to come from the frontend: sign-in and registration are then not limited per client, and the API warns at every start (ADR-0024) |
| `NT2W_DEFAULT_TIMEZONE` | The time zone of every user who has not chosen their own (`Asia/Singapore` by default) |

Look at these, and keep the defaults if they suit:

- `NT2W_SELF_REGISTRATION`: whether people may ask for an account on the Login page; an administrator approves each request.
- The quotas and per-client limits: `NT2W_CHANNELS_PER_USER`, `NT2W_FOLLOWS_PER_HOUR`, and the sign-in, registration and search limits (ADR-0020).
- `NT2W_SCHEDULE_DEFAULT_TIMES`, `NT2W_SYNC_MAX_DAYS`, `NT2W_DISCOVERY_INCLUDE_SHORTS`: when channels are checked, and what is fetched.
- `NT2W_NOTIFY_INITIAL_SYNC` and `NT2W_NOTIFY_HISTORICAL`: which newly found videos are notified.
- `NT2W_PORT`: the port where the frontend listens (3000).

## 4. Transcription and summaries

The default stack signs people in, follows channels and finds videos, but transcribes and summarises nothing: the speech models and the summary model run only when `.env` chooses them. Until then each video waits in its queue.

**In containers** (Linux, or a Mac on its CPU): list `asr` (the transcription worker) and `ollama` (the summary model's server) in `COMPOSE_PROFILES`:

```sh
COMPOSE_PROFILES=asr,ollama
```

- **Transcription** uses the model commits NT2W was tested with, the Qwen3-ASR-0.6B and forced-aligner commits that are the defaults of `NT2W_TRANSCRIPTION_MODEL_REVISION` and `NT2W_TRANSCRIPTION_ALIGNER_REVISION` (ADR-0028; `docs/release/version-manifest.md` lists them). Set them only to run other versions, and test those first. The larger model, `NT2W_TRANSCRIPTION_MODEL=Qwen/Qwen3-ASR-1.7B`, has no tested commit: set its revision to a commit of `Qwen/Qwen3-ASR-1.7B-hf`, such as the newest (`curl -s https://huggingface.co/api/models/Qwen/Qwen3-ASR-1.7B-hf | jq -r .sha`); without one the worker refuses to start and says why. `NT2W_TRANSCRIPTION_CPUS` and `NT2W_TRANSCRIPTION_MEMORY` are the container's limits. The first job downloads the models into the `model-cache` volume (about 3.5 GB for the defaults, as `scripts/transcription-worker-native.sh` notes).
- **Summaries** use `qwen3:4b-instruct` unless `NT2W_SUMMARY_MODEL` names another Ollama tag (ADR-0027, ADR-0028; `ollama list` should show the ID `0edcdef34593`). `NT2W_SUMMARY_MODEL=`, set empty, switches summaries off. `NT2W_SUMMARY_CONTEXT_TOKENS` is the context the worker sizes its prompts for. After `make up`, and before anyone follows a channel, pull the model once with `docker compose exec ollama ollama pull qwen3:4b-instruct`, or the model you set. A summary job that finds the model missing is postponed: it tries again after 30 to 60 minutes (`NT2W_JOB_POSTPONE_MINUTES`, ADR-0013), not as soon as the model arrives. Model licences differ, and some forbid commercial use: read another model's with `docker compose exec ollama ollama show --license <model>:<tag>` (`docs/release/licence-review.md`).

**Natively on a Mac**, to use its GPU, which a container cannot reach: keep `asr` and `ollama` out of `COMPOSE_PROFILES` and name the native compose files instead (`.env.example` explains each):

```sh
COMPOSE_FILE=compose.yaml:compose.native-transcription.yaml:compose.native-summary-model.yaml
```

`make up` then also starts, in the background, the transcription worker (it needs FFmpeg on the Mac) and Ollama (it needs the Ollama app), and pulls and loads `NT2W_SUMMARY_MODEL` if the Mac lacks it; `make down` stops both. They do not restart by themselves after the Mac restarts: run `make up` again. Their logs: `make transcription-log` and `make summary-model-log`.

**On a Linux host with an NVIDIA GPU**, in containers that use it (ADR-0026):

1. Install NVIDIA's driver, one that supports CUDA 13.2. On Ubuntu, `ubuntu-drivers devices` names the one it recommends; install it with `sudo ubuntu-drivers install` (or `sudo apt install nvidia-driver-<version>-open`) and restart. If the installation asks for a Secure Boot password, the restart stops at a blue screen: choose **Enroll MOK**, **Continue**, **Yes**, type that password, then **Reboot**, or the driver will not load. `nvidia-smi` then shows the GPU and a CUDA version of 13.2 or later.
2. Install the NVIDIA Container Toolkit, as NVIDIA's guide says (https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html), for Docker Engine from Docker's own repository (not the snap); its last steps are `sudo nvidia-ctk runtime configure --runtime=docker` and `sudo systemctl restart docker`. Check that `docker run --rm --gpus all ubuntu nvidia-smi` lists the GPU.
3. Keep both profiles and add `compose.nvidia.yaml` to `COMPOSE_FILE`:

   ```sh
   COMPOSE_PROFILES=asr,ollama
   COMPOSE_FILE=compose.yaml:compose.nvidia.yaml
   ```

4. `make up`. It builds the transcription image with PyTorch's CUDA build (`nt2w-transcription-cuda:local`, several GB larger than the CPU one) and gives both containers every GPU on the host.
5. Check that both use it. With `NT2W_TRANSCRIPTION_DEVICE=auto`, the worker's log line `speech models loading`, at its first job, says `device=cuda`. `docker compose exec ollama ollama ps` shows whether the summary model sits on the GPU.

- With `NT2W_TRANSCRIPTION_DEVICE=cuda` instead, a worker that finds no GPU fails each transcription rather than running on the CPU.
- This build has run on one GPU, an RTX 3060 with 12 GB, at 14.5× to 19.7× real time with the download (`docs/operations/benchmark.md`, "A second machine"). Time a few videos on your host with `make pipeline-timings` before relying on its speed, and keep `NT2W_TRANSCRIPTION_CONCURRENT_JOBS` at 1: two jobs at once have not been measured on a GPU.
- The transcription worker handles media downloaded from YouTube and can reach the GPU driver. Keep the driver and the Container Toolkit up to date with NVIDIA's security bulletins, which also cover the CUDA libraries in the image. `make scan` does not scan this image: run `scripts/scan.sh scan nt2w-transcription-cuda:local` by hand.

**A summary server elsewhere:** set `NT2W_SUMMARY_BASE_URL` to its OpenAI-compatible address, and give that server the same context length. Transcript text is then sent to it (spec §12: say so to your users).

## 5. Start, and the first administrator

1. `make up` builds the images, starts the stack and waits until every service reports healthy. The `migrate` job brings the database's schema up to date before the API starts.
2. `make create-admin ADMIN_USERNAME=<name> ADMIN_EMAIL=<address>` asks for the password twice. It refuses once an administrator exists.
3. Sign in at http://127.0.0.1:3000 (or your `NT2W_PORT`), or, while `NT2W_LAN_ACCESS=true`, from another device at `http://<this machine's address>:3000` (`hostname -I` shows the address on Ubuntu, `ipconfig getifaddr en0` on a Mac). On the **Notifications** page, add a destination (Telegram, Google Chat or Slack) and send a test: alerts reach administrators there (section 8).

`make down` stops the stack and keeps the data. `docker compose ps` shows each service and its health.

Administrators create accounts, and approve requests for them, on the **Admin** page. Shared content is never deleted automatically; the Admin page lists channels no one follows any more, and an administrator may purge one with its videos, transcripts and summaries (ADR-0019).

## 6. Reaching NT2W from other machines

The stack publishes one port, the frontend's. PostgreSQL, Redis, the API and Ollama stay on Docker's private network. With `NT2W_LAN_ACCESS=true`, which `make install` writes, the port answers on every address of the host, over plain HTTP: enough to try NT2W from a phone on a network you trust, where nobody would read the traffic (ADR-0029). Docker opens the port through its own firewall rules, so a host firewall such as ufw does not close it: `NT2W_LAN_ACCESS=false` does. For anything wider, spec §12 requires TLS and access controls. NT2W ships no reverse proxy: bring the one you know.

1. Put a reverse proxy on the same host, in front of `127.0.0.1:3000`. It must:
   - serve HTTPS only, with a valid certificate, and redirect HTTP to it;
   - pass the original `Host`, and put the client's address last in `X-Forwarded-For`, as Caddy, nginx (`proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`) and Traefik do;
   - allow request bodies and responses of ordinary size; NT2W uploads nothing large.

   A minimal Caddy configuration, which also obtains the certificate:

   ```
   nt2w.example.org {
       reverse_proxy 127.0.0.1:3000
   }
   ```

2. In `.env`, set `NT2W_LAN_ACCESS=false`, `NT2W_SESSION_COOKIE_SECURE=true`, `NT2W_PUBLIC_URL=https://nt2w.example.org` and `NT2W_TRUSTED_PROXY_HOPS=1`, then `make up`. The first keeps the plain-HTTP port on 127.0.0.1, so that the proxy is the only way in.
3. Open the host's firewall for the proxy's ports: 443, and 80 for the redirect and certificate checks. NT2W needs no other port open.

Never set `NT2W_TRUSTED_PROXY_HOPS` higher than the number of proxies that append to `X-Forwarded-For`: a client could then choose its own address and escape the sign-in limit.

Access control is NT2W's own: every page but Login and Request an account needs an account, and accounts are created or approved by an administrator. A proxy may add more (an allow-list of networks, a VPN, single sign-on in front), never less.

**AGPL.** NT2W is licensed under the AGPL-3.0. If you change its code and let others use your instance, you must offer them your changed source (AGPL §13). An unchanged instance meets this by pointing to the public repository.

## 7. Metrics

`/api/metrics` serves Prometheus metrics: jobs waiting and running per stage, the oldest due job's wait, recent failures and retries, the scheduler's heartbeat age and the open alerts. An administrator's session may read it, and so may a Prometheus that sends the metrics token.

1. Make a token of at least 32 characters with `openssl rand -hex 32`, set it as `NT2W_METRICS_TOKEN` in `.env`, and `make up`.
2. Put the same token in a file only Prometheus can read, and scrape through the proxy:

   ```yaml
   scrape_configs:
     - job_name: nt2w
       scheme: https
       metrics_path: /api/metrics
       authorization:
         type: Bearer
         credentials_file: /etc/prometheus/nt2w-metrics-token
       static_configs:
         - targets: ["nt2w.example.org"]
   ```

Without the token or a session the answer is 401, so the path may stay public; a proxy may also refuse `/api/metrics` to everyone but Prometheus's address.

## 8. Alerts and monitoring

**Alerts from NT2W.** Every `NT2W_ALERT_CHECK_SECONDS` the scheduler checks for: low free disk space, a scheduler that stopped ticking, a stage whose jobs wait without any starting, repeated failures in a stage, a backup that failed or is too old, and account requests waiting for approval (which point to Admin, then Accounts). Each new alert goes to every destination of every active administrator, and is shown on Admin, then Jobs. The thresholds are the `NT2W_ALERT_*` settings in `.env.example`. An administrator with no destination receives nothing: add one (section 5).

**Disk.** `NT2W_ALERT_DISK_PATH` is a path as the scheduler's container sees it. The default, `/`, is the disk on which Docker keeps its images and named volumes, which in a single-host install also holds the database, the models and the backups. On a Mac, `/` is Docker Desktop's virtual disk, not the Mac's. If the data lives on another disk (Docker's data root moved, or `NT2W_BACKUP_FOLDER` on a disk of its own), the scheduler must see that disk:

1. Write a compose file that mounts it, such as `compose.disk.yaml` with `services: { scheduler: { volumes: ["/srv/nt2w-backups:/watched:ro"] } }`.
2. Add it to `COMPOSE_FILE`: `COMPOSE_FILE=compose.yaml:compose.disk.yaml`.
3. Set `NT2W_ALERT_DISK_PATH=/watched`, and `make up`.

**When NT2W is entirely down.** Alerts come from NT2W itself: when the host, Docker, PostgreSQL or the scheduler is down, nothing is sent. Watch it from outside as well, with any uptime monitor you already run, on:

```sh
curl -fsS https://nt2w.example.org/api/health
```

It answers `200` with `{"status":"ok","database":"ok"}` when the frontend, the API and PostgreSQL answer, and `503` when the database does not; no answer means the host, the proxy or the stack is down. With Prometheus, alert on `up{job="nt2w"} == 0` too, and on `nt2w_scheduler_heartbeat_age_seconds` growing beyond a few minutes. The host's own monitoring should cover memory and disk.

## 9. Backups

The `backup` service dumps the database every `NT2W_BACKUP_INTERVAL_HOURS` and keeps the newest `NT2W_BACKUP_KEEP`, in a Docker volume or in `NT2W_BACKUP_FOLDER`. Copy the dumps off the machine with your own tool, and keep the key backup of section 2 apart from them. Everything else, from `make backup` to `make restore BACKUP=<file>`, is in `docs/operations/backup-and-restore.md`.

## 10. Upgrades

1. `make backup`, and note the dump's name and the current commit (`git rev-parse --short HEAD`).
2. Get the new release: `git pull`, or `git checkout <tag>`.
3. Read the new and changed settings (`git diff <previous> -- .env.example`), and add those you want to `.env`.
   - A `.env` that `make install` wrote before this release holds every setting at the default of its day, and keeps those values. Remove the lines you never changed, keeping the secrets, so that the release's defaults apply.
   - From ADR-0028 on, the model settings have defaults. If your `.env` left `NT2W_SUMMARY_MODEL` unset to keep summaries off, set it empty (`NT2W_SUMMARY_MODEL=`) now, or the upgraded worker runs summaries with `qwen3:4b-instruct`.
4. `make up`. It rebuilds the images, and the `migrate` job applies any new migration revision once, before the API and the workers start. If it fails, nothing new starts, and `docker compose logs migrate` says why.

   **Until the first release whose data is kept**, the schema is one migration revision edited in place (ADR-0004). Its revision number does not change, so `migrate` sees nothing to do and an existing database keeps the old schema; the dispatcher and scheduler then fail on every pass and never report healthy. Rebuild the database with `make db-reset`, which deletes its data, then `make create-admin` again. The first kept release replaces ADR-0004 with one new revision per schema change, and from then on this step needs nothing extra.
5. `make version-manifest`. It writes `.local/version-manifest-host.md`, with this host's CPU architecture, GPU, Docker's versions and runtimes, and the IDs of the images just built: keep it with your notes for this deployment. It also rewrites `docs/release/version-manifest.md`, which stays unchanged unless you changed a pinned file; `git checkout -- docs/release/version-manifest.md` puts it back before the next `git pull`.

Going back to the previous release is in `docs/operations/backup-and-restore.md` ("Upgrades, and going back").

## 11. Logs

| What | Where |
|---|---|
| Each service in Docker | `docker compose logs <service>` (add `--follow`, `--since 1h`). Services: `api`, `migrate`, `dispatcher`, `worker`, `scheduler`, `backup`, `frontend`, `postgres`, `redis`, and with their profiles `transcription-worker` and `ollama` |
| Kept by Docker | Rotated files, at most `NT2W_LOG_MAX_FILES` of `NT2W_LOG_MAX_SIZE` each per service, in Docker's data root |
| The native workers on a Mac | `make transcription-log` and `make summary-model-log` (files `.local/transcription-worker.log` and `.local/summary-model.log`) |
| Jobs and failures | The Admin jobs page |

The backend's logs are one JSON object per line (`NT2W_LOG_FORMAT=json`), with request, run, job and video IDs, and never passwords, tokens, webhook addresses or transcript text. `NT2W_LOG_FORMAT=console` is easier to read by eye.

## Checklist

- [ ] `make install`; `.env` exists and is readable by you only.
- [ ] `make backup-key`, stored apart from the dumps, with its passphrase elsewhere.
- [ ] `NT2W_SESSION_COOKIE_SECURE=true`, `NT2W_PUBLIC_URL`, `NT2W_TRUSTED_PROXY_HOPS=1` behind the proxy.
- [ ] Where transcription and summaries run chosen in `.env`; any model other than the defaults tested, and its licence read.
- [ ] `make up`; `docker compose ps` shows every service healthy.
- [ ] `make create-admin`; an administrator's destination added and tested.
- [ ] HTTPS through the reverse proxy, and `NT2W_LAN_ACCESS=false`; nothing else exposed.
- [ ] An outside check on `/api/health`; Prometheus with the metrics token, if you run it.
- [ ] The first backup in the backup folder (`docker compose logs backup`), copied off the machine.
