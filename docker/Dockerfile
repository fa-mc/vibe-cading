FROM python:3.11-slim

# Non-root user model (OSS-portable; UID/GID overridable per host).
# Pinned to 1000 by default — the conventional first-user UID on Debian/Ubuntu
# hosts. Override via build args on a host whose user UID differs:
#   USER_UID=$(id -u) USER_GID=$(id -g) docker compose -f docker/compose.yaml up -d --build
ARG USERNAME=dev
ARG USER_UID=1000
ARG USER_GID=1000

# Install system dependencies required by OpenCASCADE/CadQuery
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
    xdg-utils \
    && rm -rf /var/lib/apt/lists/*

# Install GitHub CLI (gh) from the official apt repository
RUN curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
        | gpg --dearmor -o /usr/share/keyrings/githubcli-archive-keyring.gpg \
    && chmod go+r /usr/share/keyrings/githubcli-archive-keyring.gpg \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
        > /etc/apt/sources.list.d/github-cli.list \
    && apt-get update && apt-get install -y gh \
    && rm -rf /var/lib/apt/lists/*

# Install CadQuery and the standalone OCP CAD viewer package (ocp_vscode) into
# system site-packages (world-readable — usable by the non-root runtime user).
RUN pip install --no-cache-dir cadquery ocp_vscode

# Create the non-root dev user with passwordless sudo (strictly less privileged
# than running as root by default, while allowing ownership or package fixes if
# needed in a container session).
# The GID may already exist in the base image — 20 is `dialout` in Debian and
# `staff` on macOS, so a Docker Desktop user passing their host GID would
# otherwise hit `groupadd: GID '20' already exists` and fail the build. Reuse a
# pre-existing GID rather than failing; `useradd --gid` takes the numeric id
# either way, so the group's *name* does not matter.
RUN (getent group ${USER_GID} > /dev/null || groupadd --gid ${USER_GID} ${USERNAME}) \
    && useradd  --uid ${USER_UID} --gid ${USER_GID} -m -s /bin/bash ${USERNAME} \
    && echo "${USERNAME} ALL=(root) NOPASSWD:ALL" > /etc/sudoers.d/${USERNAME} \
    && chmod 0440 /etc/sudoers.d/${USERNAME}

USER ${USERNAME}
