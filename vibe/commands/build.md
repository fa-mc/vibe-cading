---
description: Run python build.py to regenerate every STEP file in build.toml
argument-hint: [--list] [--config build.toml]
---

Before exporting for printing (skip for `--list` or agent-initiated validation-only runs whose output is not delivered for printing): per [vibe/INSTRUCTIONS.md](../INSTRUCTIONS.md) ("Exporting Models — Confirm Profile / Filament First"):

1. Resolve available profiles and the active default **from the same cwd/env as the export** (`PRINT_PROFILE` env → `.env` via `VIBE_ENV_PATH`/cwd/repo root → `fdm_standard`; merged `vibe_cading/print_profiles.json` + resolved `print_profiles_user.json`) and confirm which listed profile/filament to use if not already named in the request. If the requested filament has no matching profile key, ask whether to pick an existing profile or calibrate one first — never pass an unlisted name (it falls back to `fdm_standard` with only a one-time stderr warning).
2. Inspect the config file `build.py` will read (default [build.toml](../../build.toml), or the path passed via `--config`) for `[[build]]` entries that pin `profile`/`material` (or invoke classes with a literal non-`None` default): `PRINT_PROFILE` governs **only** unpinned targets. Verify pinned names against the listed keys (flagging any unresolvable pin as falling back to `fdm_standard`), surface pinned targets before building, and ask whether to keep them or override them via a targeted export without editing `build.toml` — e.g. `PRINT_PROFILE=<confirmed> python3 vibe_cading/tools/render_3d.py <model> --params <params...> profile=<confirmed> --export output/<path>.step` (using `material=<confirmed>` where the class names its parameter `material`).
3. Always pass the confirmed profile explicitly (never omit it, since cwd `.env` lookup varies between primary checkouts and worktrees):

```
PRINT_PROFILE=<confirmed> python3 build.py $ARGUMENTS
```

After it completes:

1. Report which `[[build]]` entries succeeded / failed (one line each), noting each entry's effective resolved profile (`PRINT_PROFILE=<confirmed>`, pinned key, or `fdm_standard` fallback if a pinned key is unlisted).
2. For any failure, surface the relevant traceback and propose a root-cause hypothesis — but do **not** modify model code without explicit user approval.
3. Output STEP files land in `output/` (git-ignored). Do not commit them.
