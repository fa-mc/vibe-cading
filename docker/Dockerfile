ARG USERNAME=dev
ARG USER_UID=1000
ARG USER_GID=1000

FROM python:3.11-slim AS base

# Non-root user model (OSS-portable; UID/GID overridable per host).
# Pinned to 1000 by default — the conventional first-user UID on Debian/Ubuntu
# hosts. Override via build args on a host whose user UID differs:
#   USER_UID=$(id -u) USER_GID=$(id -g) docker compose -f docker/compose.yaml up -d --build
ARG USERNAME=dev
ARG USER_UID=1000
ARG USER_GID=1000

# Install system dependencies required by OpenCASCADE (CadQuery / build123d)
RUN apt-get update && apt-get install -y \
    git \
    libgl1 \
    libglib2.0-0 \
    libxrender1 \
    fontconfig \
    fonts-liberation \
    curl \
    gnupg \
    ca-certificates \
    sudo \
    && rm -rf /var/lib/apt/lists/*

# Install GitHub CLI (gh) from the official apt repository
RUN curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
        | gpg --dearmor -o /usr/share/keyrings/githubcli-archive-keyring.gpg \
    && chmod go+r /usr/share/keyrings/githubcli-archive-keyring.gpg \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
        > /etc/apt/sources.list.d/github-cli.list \
    && apt-get update && apt-get install -y gh \
    && rm -rf /var/lib/apt/lists/*

# Create the non-root dev user with passwordless sudo (strictly less privileged
# than running as root by default, while allowing ownership or package fixes if
# needed in a container session). Stay root in `base` so leaf stages install into
# system site-packages cleanly before switching `USER ${USERNAME}`.
# The GID may already exist in the base image — 20 is `dialout` in Debian and
# `staff` on macOS, so a Docker Desktop user passing their host GID would
# otherwise hit `groupadd: GID '20' already exists` and fail the build. Reuse a
# pre-existing GID rather than failing; `useradd --gid` takes the numeric id
# either way, so the group's *name* does not matter.
RUN (getent group ${USER_GID} > /dev/null || groupadd --gid ${USER_GID} ${USERNAME}) \
    && useradd --uid ${USER_UID} --gid ${USER_GID} -m -s /bin/bash ${USERNAME} \
    && echo "${USERNAME} ALL=(root) NOPASSWD:ALL" > /etc/sudoers.d/${USERNAME} \
    && chmod 0440 /etc/sudoers.d/${USERNAME}

# ── cadquery target (opt-in dual-backend + VTK PNG stage) ────────────────────
# Build with: docker build --target cadquery -f docker/Dockerfile .
# Layers build123d==0.12.0 (--no-deps) + non-OCP deps atop cadquery==2.8.0 so
# VTK PNG rendering (render_png.py) and legacy CadQuery scripts run alongside
# native build123d models without replacing cadquery-ocp.
FROM base AS cadquery
ARG USERNAME=dev
COPY requirements-ci-build123d-deps.txt /tmp/requirements-ci-build123d-deps.txt
RUN pip install --no-cache-dir cadquery==2.8.0 \
    && pip install --no-cache-dir --no-deps build123d==0.12.0 \
    && pip install --no-cache-dir -r /tmp/requirements-ci-build123d-deps.txt \
    && rm -f /tmp/requirements-ci-build123d-deps.txt
USER ${USERNAME}

# ── build123d target (default final stage for docker compose; zero-CadQuery) ─
# Build explicitly with: docker build --target build123d -f docker/Dockerfile .
FROM base AS build123d
ARG USERNAME=dev
RUN pip install --no-cache-dir build123d==0.12.0
USER ${USERNAME}
