---
description: List presets or export a single STEP/STL file on demand via vibe_cading/tools/export.py
argument-hint: [--list] | --preset <id> | <module.path.ClassName> [--format step|stl] [--out path] [--params k=v ...] [--profile name] [--check-topology]
---

Export the requested artifact using the active tolerance profile (`PRINT_PROFILE` → `.env` → `fdm_standard`), or the profile explicitly requested by the user:

```bash
python3 vibe_cading/tools/export.py $ARGUMENTS
```

- Resolution precedence: CLI `--profile` > preset top-level `profile = "<name>"` in `local/presets.toml` > active `PRINT_PROFILE` / `.env` > `fdm_standard`.
- Pass `--profile <name>` when the user names a specific profile/filament. Stop and ask only if the named profile does not exist in shipped `vibe_cading/print_profiles.json` or `local/print_profiles_user.json`.
- If a target preset also pins `profile`/`material` inside `[presets.<id>.params]`, note that in the summary (or override via `--params profile=<name>` if requested).
- Report the exported path and the tolerance profile used in the delivery summary. Outputs default to `tmp/exports/<id_or_ClassName>.<ext>` (git-ignored) unless `--out` is passed; never commit generated STEP/STL files.
