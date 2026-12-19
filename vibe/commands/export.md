---
description: List presets or export a single STEP/STL file on demand via vibe_cading/tools/export.py
argument-hint: [--list] | --preset <id> | <module.path.ClassName> [--format step|stl] [--out path] [--params k=v ...] [--profile name] [--check-topology]
---

Before exporting any printable model (unless the request explicitly names a tolerance profile or filament, or targets an exempt profile-independent calibration gauge), follow the **Confirm Profile / Filament First** rule in [vibe/INSTRUCTIONS.md](../INSTRUCTIONS.md):

1. List available profiles (shipped `vibe_cading/print_profiles.json` merged with resolved `print_profiles_user.json`) and check the active default (`PRINT_PROFILE` → `.env` → `fdm_standard`).
2. Inspect the target preset (via `python3 vibe_cading/tools/export.py --list --json` or `local/presets.toml`) for any pinned `profile`/`material` parameter: `PRINT_PROFILE` governs only unpinned targets. Confirm which profile/filament to use (and whether to keep or override any pinned value via `--params profile=<name>` / `--params material=<name>`).
3. Export the single requested artifact:

```bash
python3 vibe_cading/tools/export.py --profile <confirmed> $ARGUMENTS
```

Outputs default to `tmp/exports/<id_or_ClassName>.<ext>` (git-ignored) unless `--out` is passed. Never commit generated STEP/STL files.
