---
description: List presets or export a single STEP/STL/3MF file on demand via vibe_cading/tools/export.py
argument-hint: [--list] | --preset <id> | <module.path.ClassName> [--format step|stl|3mf] [--out path] [--embed-step] [--intent-sidecar] [--no-intent] [--params k=v ...] [--profile name] [--check-topology]
---

Export the requested artifact using the active tolerance profile (`PRINT_PROFILE` → `.env` → `fdm_standard`), or the profile explicitly requested by the user:

```bash
python3 vibe_cading/tools/export.py $ARGUMENTS
```

- Resolution precedence: CLI `--profile` > preset top-level `profile = "<name>"` in `local/presets.toml` > active `PRINT_PROFILE` / `.env` > `fdm_standard`.
- Pass `--profile <name>` when the user names a specific profile/filament. Stop and ask only if the named profile does not exist in shipped `vibe_cading/print_profiles.json` or `local/print_profiles_user.json`.
- If a target preset also pins `profile`/`material` inside `[presets.<id>.params]`, note that in the summary (or override via `--params profile=<name>` if requested).
- For printable parts, prefer `--format 3mf --embed-step` (slicer-ready 3MF with embedded `ManufacturingIntent` v1.0 and `Metadata/source.step`); note `export.py` still defaults to `step` when neither `--format`, `--out` suffix, nor preset `format` specifies otherwise. `.3mf` and `.step` exports embed `ManufacturingIntent` v1.0 by default (pass `--intent-sidecar` for `<stem>.intent.json` or `--no-intent` to omit metadata). See [docs/manufacturing-intent.md](../../docs/manufacturing-intent.md).
- Report the exported path and the tolerance profile used in the delivery summary. Outputs default to `tmp/exports/<id_or_ClassName>.<ext>` (git-ignored) unless `--out` is passed; never commit generated STEP/STL/3MF files.
