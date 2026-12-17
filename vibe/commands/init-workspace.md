---
description: Initialize the local workspace (tmp/, print_profiles_user.json, .env)
---

Perform the workspace initialization steps documented in `vibe/INSTRUCTIONS.md` under "Workspace Initialization":

1. Ensure the git-ignored directory `tmp/` exists in the active worktree (create it if missing).
2. For calibrated printer tolerances shared across all worktrees without symlinks, prefer `${XDG_CONFIG_HOME:-~/.config}/vibe-cading/print_profiles_user.json` (do not create a worktree-local `print_profiles_user.json` if a shared XDG file exists — a local copy shadows the XDG file completely and is deleted on `git worktree remove`). If neither that file nor a local `print_profiles_user.json` exists, copy `print_profiles.json.example` to `${XDG_CONFIG_HOME:-~/.config}/vibe-cading/print_profiles_user.json` (or local `print_profiles_user.json` on a single-clone setup) without overwriting any existing calibrated profile.
3. If `.env` does not yet exist in the active worktree: on a fresh clone copy `.env.example` to `.env`; in a linked worktree, **prefer file-copying** the primary checkout's `.env` (`cp` without printing secret values) so both `gh` and Python (`PRINT_PROFILE`) work automatically (keep `.env` per worktree — never symlink across worktrees). If sourcing the primary `.env` by path for `gh` instead, also pass `VIBE_ENV_PATH=<primary>/.env` for Python/CLI runs.
4. Report what changed (or "already initialized" for files that were already present).

Do **not** modify any tracked configuration files. Do **not** install pip packages — the Docker container (or local Python environment) already provides every dependency.
