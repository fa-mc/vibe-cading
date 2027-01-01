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
- For printable parts, prefer `--format 3mf --embed-step` (slicer-ready 3MF with embedded `ManufacturingIntent` v1.0 and `Metadata/source.step`); note `export.py` still defaults to `step` when neither `--format`, `--out` suffix, nor preset `format` specifies otherwise. `.3mf` and `.step` exports embed `ManufacturingIntent` v1.0 by default (reading a model's `manufacturing_intent()` hook if declared; pass `--intent-sidecar` for `<stem>.intent.json` or `--no-intent` to omit metadata). See [docs/manufacturing-intent.md](../../docs/manufacturing-intent.md).
- Report the exported path and the tolerance profile used in the delivery summary. Outputs default to `tmp/exports/<id_or_ClassName>.<ext>` (git-ignored) unless `--out` is passed; never commit generated STEP/STL/3MF files.

## Python 3MF Exports (`export_3mf()` / `Assembly.export_3mf()`)

New printable model classes declare `manufacturing_intent(self) -> ManufacturingIntent` (`ManufacturingIntentProtocol`; see `parts/foldable_foosball/foosball.py`) by default so `export.py` and `design_build.py` embed it automatically. Because `export.py` and `design_build.py` read only the top-level exported class's hook, multi-part kit classes must declare their own `manufacturing_intent()` that reads each component's hook via `get_manufacturing_intent(instance)` and merges/scopes it per body (transforming spatial selectors, axes, and load vectors by each part's placement, or using `BodySelector`).

Unlike `export.py` and `design_build.py`, direct Python `export_3mf()`, `Solid.export_3mf()`, and `Assembly.export_3mf()` calls default to `intent=None` and do **not** auto-embed `ManufacturingIntent` (nor read a model's `manufacturing_intent()` hook — read any class-declared hook first with `vibe_cading.design.protocol.get_manufacturing_intent(instance)`). Always synthesize `intent=` via `synthesize_intent()`, encode any part- or body-specific slicing, structural, orientation, or tolerance guidance in `declared=ManufacturingIntent(...)` (rather than chat prose alone), and verify `extract_intent_from_3mf()` returns the embedded intent:

```python
from vibe_cading.design.intent import (
    BodySelector, ManufacturingIntent, OrientationIntent, PartIdentity,
    RegionRequirement, ReinforcedRegion, SlicingHints, StructuralIntent,
    ToleranceContract, extract_intent_from_3mf, synthesize_intent,
)
from vibe_cading.print_settings import resolve_profile

prof = resolve_profile()  # or resolve_profile("<profile_name>", strict=True)
bb = asm.bounding_box()   # or solid.bounding_box()
declared = ManufacturingIntent(
    part=PartIdentity(name="custom_kit", bodies=asm.to_body_specs()),  # omit bodies for single Solid
    tolerances=ToleranceContract(
        baked_in=True,                      # set False if geometry is nominal (no clearance baked in)
        elephant_foot_relief_modeled=True,  # set True only when bottom-edge chamfer/relief is modeled
    ),
    orientation=OrientationIntent(allow_auto_reorient=False),
    structural=StructuralIntent(
        min_wall_loops=4,
        min_infill_pct=25,
        preferred_infill_patterns=("gyroid",),
        reinforced_regions=(
            ReinforcedRegion(
                label="coupler_solid",
                selector=BodySelector("coupler"),  # must match asm.parts[i].name (or omit / use WholePartSelector() for single Solid)
                requirement=RegionRequirement(min_wall_loops=6, solid=True),
                reason="High torque transfer on coupler body",
                strength="must",
            ),
        ),
    ),
    slicing_hints=SlicingHints(
        wall_order="inner_outer",
        scarf_seam="forbid",
        seam_policy="aligned",
    ),
)
intent = synthesize_intent(
    declared=declared,
    part_name="custom_kit",
    bbox_mm=((bb.xmin, bb.ymin, bb.zmin), (bb.xmax, bb.ymax, bb.zmax)),
    body_count=len(asm.parts),  # len(asm.parts) for monolithic assembly parts, or solid.solid_count
    source_format="3mf",
    profile_name=prof.name,
    profile_process=prof.process,
    profile_applied=True,       # set True only when geometry was built with prof clearances
    profile_grades=prof,        # pass None when profile_applied=False
)
asm.export_3mf(out_path, embed_step=True, intent=intent)  # auto-populates source_sha256
embedded = extract_intent_from_3mf(out_path)
assert embedded is not None and embedded.structural == declared.structural
```
