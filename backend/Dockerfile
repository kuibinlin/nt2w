# Two images from one Dockerfile (spec §19.10, ADR-0013):
#   app (the default, last stage): the API, the migrate job, the dispatcher and
#       the general worker; no PyTorch.
#   asr: the transcription worker, which downloads and transcribes. The same
#       code in the asr-env/ environment (PyTorch, transformers, numpy; spec §18.2),
#       with FFmpeg. Built only by `docker compose --profile asr`, which passes
#       the repository's asr-env/ folder as the build context named `asr-env`.
#       The build argument TORCH_BUILD chooses PyTorch's build: `cpu`, the
#       default, or `cuda` for a host with an NVIDIA GPU (compose.nvidia.yaml,
#       ADR-0026).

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

# The asr-env/ project installs the backend from ../backend, so the two are copied to
# /src/asr-env and /src/backend, side by side as in the repository.
FROM python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS asr-build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
ARG TORCH_BUILD=cpu
WORKDIR /src/asr-env
COPY --from=asr-env pyproject.toml uv.lock .python-version ./
COPY pyproject.toml uv.lock .python-version /src/backend/
# The model libraries first, so that a code change does not reinstall PyTorch.
RUN uv sync --locked --no-dev --no-default-groups --group "$TORCH_BUILD" --no-install-package nt2w
COPY src /src/backend/src
RUN uv sync --locked --no-dev --no-default-groups --group "$TORCH_BUILD" --no-editable

FROM python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS asr
# FFmpeg converts the download and decodes it for the models (spec §18.1).
# Debian's package, from the base image's release (trixie); its exact version is
# not pinned yet (docs/dependency-baseline.md).
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
# The base image's pip installs nothing here (uv built the environment), and
# the packages it vendors carry known vulnerabilities (WI-028).
RUN python -m pip uninstall --yes --quiet pip \
    && groupadd --system --gid 10001 nt2w \
    && useradd --system --uid 10001 --gid nt2w --no-create-home nt2w \
    && mkdir /models \
    && chown nt2w:nt2w /models
WORKDIR /app
COPY --from=asr-build /app/.venv /app/.venv
# The models are downloaded into /models, a named volume, on the first job (spec §19.9).
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/models \
    HF_HUB_DISABLE_PROGRESS_BARS=1
USER nt2w
CMD ["python", "-m", "nt2w.worker_main", "transcription"]

FROM python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS app
# As in the asr stage: no pip at run time.
RUN python -m pip uninstall --yes --quiet pip \
    && groupadd --system --gid 10001 nt2w \
    && useradd --system --uid 10001 --gid nt2w --no-create-home nt2w
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY alembic.ini ./
COPY migrations ./migrations
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1
USER nt2w
EXPOSE 8000
CMD ["uvicorn", "--factory", "nt2w.main:create_app_from_environment", "--host", "0.0.0.0", "--port", "8000"]
