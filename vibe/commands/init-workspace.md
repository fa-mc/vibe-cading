---
description: Initialize the local workspace (tmp/, print_profiles_user.json, .env)
---

Perform the workspace initialization steps documented in `vibe/INSTRUCTIONS.md` under "Workspace Initialization":

1. Ensure the git-ignored directory `tmp/` exists (create it if missing).
2. If `print_profiles_user.json` does not yet exist, copy `print_profiles.json.example` to `print_profiles_user.json` so the user can override printer-specific tolerances locally without a dirty git history.
3. If `.env` does not yet exist, copy `.env.example` to `.env`.
4. Report what changed (or "already initialized" for files that were already present).

Do **not** modify any tracked configuration files. Do **not** install pip packages — the Docker container (or local Python environment) already provides every dependency.
