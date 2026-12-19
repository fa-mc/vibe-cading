---
description: Initialize the local workspace (tmp/, local/print_profiles_user.json, .env)
---

Perform the workspace initialization steps documented in `vibe/INSTRUCTIONS.md` under "Workspace Initialization":

1. Ensure the git-ignored directory `tmp/` exists in the active worktree (create it if missing).
2. Non-secret user files (`print_profiles_user.json`, `presets.toml`) live in git-ignored `<primary_checkout_root>/local/` (shared across all linked `.worktrees/<slug>` worktrees without symlinks and visible inside Docker bind-mounts). If `<primary_root>/local/print_profiles_user.json` does not exist (and no legacy/XDG file is already in use), copy `print_profiles.json.example` to `<primary_root>/local/print_profiles_user.json` without overwriting any existing calibrated profile.
3. If `.env` does not yet exist in the active worktree: on a fresh clone copy `.env.example` to `.env`; in a linked worktree, **prefer file-copying** the primary checkout's `.env` (`cp` without printing secret values) so both `gh` and Python (`PRINT_PROFILE`) work automatically (keep `.env` per worktree, separate from `local/`, and never symlink across worktrees). If sourcing the primary `.env` by path for `gh` instead, also pass `VIBE_ENV_PATH=<primary>/.env` for Python/CLI runs.
4. Report what changed (or "already initialized" for files that were already present).

Do **not** modify any tracked configuration files. Do **not** install pip packages — the Docker container (or local Python environment) already provides every dependency.
