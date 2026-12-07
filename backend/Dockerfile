# Two images from one Dockerfile (spec §19.10, ADR-0013):
#   app (the default, last stage): the API, the migrate job, the dispatcher and
#       the general worker; no PyTorch.
#   asr: the transcription worker, which downloads and transcribes. The same
#       code in the asr/ environment (PyTorch, transformers, numpy; spec §18.2),
#       with FFmpeg. Built only by `docker compose --profile asr`, which passes
#       the repository's asr/ folder as the build context named `asr-project`.

FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

FROM python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
# Dependencies first, so that a code change does not reinstall them.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

# The asr/ project installs the backend from ../backend, so both keep their places.
FROM python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS asr-build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /src/asr
COPY --from=asr-project pyproject.toml uv.lock .python-version ./
COPY pyproject.toml uv.lock .python-version /src/backend/
# The model libraries first, so that a code change does not reinstall PyTorch.
RUN uv sync --locked --no-dev --no-install-package n2watch
COPY src /src/backend/src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS asr
# FFmpeg converts the download and decodes it for the models (spec §18.1).
# Debian's package, from the base image's release (trixie); its exact version is
# not pinned yet (docs/dependency-baseline.md).
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
RUN groupadd --system --gid 10001 n2watch \
    && useradd --system --uid 10001 --gid n2watch --no-create-home n2watch \
    && mkdir /models \
    && chown n2watch:n2watch /models
WORKDIR /app
COPY --from=asr-build /app/.venv /app/.venv
# The models are downloaded into /models, a named volume, on the first job (spec §19.9).
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/models \
    HF_HUB_DISABLE_PROGRESS_BARS=1
USER n2watch
CMD ["python", "-m", "n2watch.worker_main", "transcription"]

FROM python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS app
RUN groupadd --system --gid 10001 n2watch \
    && useradd --system --uid 10001 --gid n2watch --no-create-home n2watch
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY alembic.ini ./
COPY migrations ./migrations
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1
USER n2watch
EXPOSE 8000
CMD ["uvicorn", "--factory", "n2watch.main:create_app_from_environment", "--host", "0.0.0.0", "--port", "8000"]
