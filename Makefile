# Developer commands for NT2W. `make help` lists them.
#
# The backend runs through uv, the frontend through pnpm on the Node version in
# frontend/.node-version (through fnm when it is installed, as on a developer
# machine; CI installs that Node version itself).

.DEFAULT_GOAL := help
SHELL := /bin/sh

BACKEND := cd backend && uv run --locked
FNM := $(if $(shell command -v fnm),fnm exec --using=.node-version)
FRONTEND := cd frontend && $(FNM) pnpm --silent

# Testcontainers starts PostgreSQL for the integration tests. It needs the
# address of the current Docker engine, and the engine's socket path inside
# the Docker VM for its clean-up container.
export DOCKER_HOST ?= $(shell docker context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null)
export TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE ?= /var/run/docker.sock

.PHONY: help install check format format-check lint types test api-types up down transcription-worker-native transcription-log summary-model-log create-admin db-reset stack-test load-test criteria pipeline-timings

help: ## List the commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-13s %s\n", $$1, $$2}'

install: ## Install locked dependencies, the git hooks and a local .env
	git config core.hooksPath .githooks
	cd backend && uv sync --locked
	cd frontend && $(FNM) pnpm install --frozen-lockfile
	@if [ ! -f .env ]; then \
		sed -e "s/^NT2W_POSTGRES_PASSWORD=.*/NT2W_POSTGRES_PASSWORD=$$(openssl rand -hex 24)/" \
			-e "s/^NT2W_REDIS_PASSWORD=.*/NT2W_REDIS_PASSWORD=$$(openssl rand -hex 24)/" \
			-e "s/^NT2W_SESSION_COOKIE_SECURE=.*/NT2W_SESSION_COOKIE_SECURE=false/" \
			-e "s/^NT2W_NOTIFICATION_KEY=.*/NT2W_NOTIFICATION_KEY=$$(openssl rand -base64 32 | tr '+/' '-_')/" \
			.env.example > .env; \
		echo "Created .env with random database and Redis passwords and a notification key, for plain HTTP on this machine."; \
	fi
	@if [ -n "$$(tail -c 1 .env)" ]; then \
		echo >> .env; \
	fi  # .env did not end with a newline: a setting added below would have joined its last line
	@if ! grep -q '^NT2W_REDIS_PASSWORD=' .env; then \
		echo "NT2W_REDIS_PASSWORD=$$(openssl rand -hex 24)" >> .env; \
		echo "Added a random Redis password to .env."; \
	fi
	@if ! grep -q '^NT2W_NOTIFICATION_KEY=' .env; then \
		echo "NT2W_NOTIFICATION_KEY=$$(openssl rand -base64 32 | tr '+/' '-_')" >> .env; \
		echo "Added a random notification key to .env."; \
	fi
	@chmod 600 .env  # it holds passwords: readable by its owner only

check: format-check lint types test ## Format check, lint, types, tests and API types: run before every commit
	scripts/api-types.sh --check

format: ## Format everything
	$(BACKEND) ruff format .
	$(FRONTEND) format

format-check: ## Fail if anything is not formatted
	$(BACKEND) ruff format --check .
	$(FRONTEND) format:check

lint: ## Lint, including the import boundaries and the asr/ lockfile
	$(BACKEND) ruff check .
	$(BACKEND) lint-imports
	# asr/ installs the backend too, so a backend dependency change must re-lock it.
	cd asr && uv lock --check
	$(FRONTEND) lint

types: ## Strict type checks
	$(BACKEND) mypy
	$(FRONTEND) typecheck

test: ## Unit and integration tests (needs Docker for PostgreSQL)
	$(BACKEND) pytest
	$(FRONTEND) test

api-types: ## Regenerate the frontend's API types after changing the API
	scripts/api-types.sh

up: ## Build and start the stack, with the parts .env chooses; the frontend is on http://127.0.0.1:3000
	scripts/summary-model-native.sh start
	docker compose up --build --detach --wait
	scripts/transcription-worker-native.sh start

down: ## Stop the stack, keeping the database and the models
	scripts/transcription-worker-native.sh stop
	docker compose down
	scripts/summary-model-native.sh stop

transcription-worker-native: ## Run the transcription worker on this machine in this terminal (make up starts it in the background when .env chooses it)
	scripts/transcription-worker-native.sh

transcription-log: ## Follow the log of the transcription worker make up started on this machine
	@[ -f .local/transcription-worker.log ] || { echo "No log here: make up starts a transcription worker on this machine only when COMPOSE_FILE in .env names compose.native-transcription.yaml. One in its container logs to: docker compose logs -f transcription-worker"; exit 1; }
	tail -n 40 -f .local/transcription-worker.log

summary-model-log: ## Follow the log of the summary model's server make up started on this machine
	@[ -f .local/summary-model.log ] || { echo "No log here: make up starts the summary model's server on this machine only when COMPOSE_FILE in .env names compose.native-summary-model.yaml. One in its container logs to: docker compose logs -f ollama"; exit 1; }
	tail -n 40 -f .local/summary-model.log

create-admin: ## Create the first administrator: make create-admin ADMIN_USERNAME=name ADMIN_EMAIL=address
	@test -n "$(ADMIN_USERNAME)" -a -n "$(ADMIN_EMAIL)" || { echo "Usage: make create-admin ADMIN_USERNAME=name ADMIN_EMAIL=address"; exit 1; }
	docker compose exec api python -m nt2w.accounts.create_admin --username "$(ADMIN_USERNAME)" --email "$(ADMIN_EMAIL)"

# The two volumes by name: `down --volumes` would also delete the models of
# the profiles .env chooses.
db-reset: ## Delete the local database and job queue, keeping the models, and start again from the migration (ADR-0004)
	$(MAKE) down
	project=$$(docker compose config --format json | jq --raw-output .name) && \
		docker volume rm "$${project}_postgres-data" "$${project}_redis-data"
	$(MAKE) up

stack-test: ## End to end: a clean copy of the committed tree, installed, started and checked
	scripts/stack-test.sh

load-test: ## Synthetic library of 100 accounts and 5,000 subscriptions in a throwaway stack: latency, isolation and queue lag (minutes; not in check or CI)
	scripts/load-test.sh

criteria: ## List acceptance criteria that no test names
	scripts/untested-criteria.sh

pipeline-timings: ## How long each video took to download, transcribe and summarise on this host, from the running stack's jobs (docs/operations/benchmark.md)
	docker compose exec -T postgres psql --username=nt2w --dbname=nt2w < scripts/pipeline-timings.sql

.PHONY: scan sbom

scan: ## Known vulnerabilities with a fix in the lockfiles and images, with Trivy (Docker); exceptions in .trivyignore.yaml
	scripts/scan.sh scan

sbom: ## A CycloneDX bill of materials for each image, into .local/sbom/ (Docker)
	scripts/scan.sh sbom

.PHONY: version-manifest third-party-notices

version-manifest: ## Write docs/release/version-manifest.md from the pins, and this host's record into .local/
	scripts/version-manifest.sh

third-party-notices: ## Write THIRD_PARTY_NOTICES.md from the lockfiles and installed packages (needs asr/.venv: cd asr && uv sync --locked)
	scripts/third-party-notices.sh

.PHONY: browser-test screenshots

browser-test: ## Pages in a browser at phone and desktop widths, with the axe accessibility check (Docker)
	scripts/browser-test.sh

screenshots: ## Screenshots at phone and desktop widths, light and dark, into frontend/screenshots/ (Docker)
	scripts/browser-test.sh screenshots

.PHONY: backup restore backup-key restore-key

backup: ## Back up the database now, into the backup folder (docs/operations/backup-and-restore.md)
	docker compose run --rm backup nt2w-backup once

restore: ## Replace the database with a backup, empty Redis and start again: make restore BACKUP=file
	@test -n "$(BACKUP)" || { echo "Usage: make restore BACKUP=file (a dump here, or a name in the backup folder)"; exit 1; }
	scripts/restore.sh "$(BACKUP)"

backup-key: ## Write the notification key, encrypted, to a file kept apart from the backups: make backup-key KEY_BACKUP=file
	@test -n "$(KEY_BACKUP)" || { echo "Usage: make backup-key KEY_BACKUP=file"; exit 1; }
	scripts/notification-key.sh backup "$(KEY_BACKUP)"

restore-key: ## Put the notification key from a key backup into .env: make restore-key KEY_BACKUP=file
	@test -n "$(KEY_BACKUP)" || { echo "Usage: make restore-key KEY_BACKUP=file"; exit 1; }
	scripts/notification-key.sh restore "$(KEY_BACKUP)"
