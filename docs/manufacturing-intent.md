# Manufacturing Intent Contract (`v1.0`)

A CAD-agnostic, slicer-agnostic metadata contract (`schema_version: "1.0"`) for transferring **design intent, baked-in tolerances, material requirements, build orientation, structural load paths, functional features, and advisory slicing hints** from CAD generators to an intelligent slicer.

## Schema & Reference Implementation

- **Pure-stdlib Python contract:** [`vibe_cading/design/intent.py`](../vibe_cading/design/intent.py) (zero `OCP`, `cadquery`, `build123d`, `trimesh`, or `manifold3d` dependencies).
- **Authoritative JSON Schema (Draft 2020-12):** [`vibe_cading/design/schemas/manufacturing_intent_v1.schema.json`](../vibe_cading/design/schemas/manufacturing_intent_v1.schema.json) (CI-verified byte-identical to `manufacturing_intent_json_schema()`, with Draft 2020-12 parity tests enforced in CI). Note that Python `ManufacturingIntent.from_dict()` additionally enforces cross-field and numeric invariants beyond JSON Schema syntax (non-zero axis/normal vectors, `min <= max` bounding/layer-height/temperature ordering, unique body/feature IDs, and strict non-float integer checks).
- **Model hook (opt-in at runtime, declared by default on new in-repo printable models):** [`vibe_cading/design/protocol.py`](../vibe_cading/design/protocol.py) (`ManufacturingIntentProtocol`, `get_manufacturing_intent()`). Models declare either a `MANUFACTURING_INTENT` attribute or a `manufacturing_intent() -> ManufacturingIntent` method.
- **Pure-stdlib 3MF packer & reader:** [`vibe_cading/geometry/threemf.py`](../vibe_cading/geometry/threemf.py) (`pack_3mf_bytes`, `read_3mf_intent`, `read_3mf_source_step`, `inspect_3mf`).

## Coordinate Frame, Units & Scale Checks

- All coordinates and dimensions are in millimetres (`mm`), degrees (`deg`), Celsius (`C`), and right-handed Z-up (`coordinate_frame: "cad_z_up_mm"`).
- This toolkit writes right-handed Z-up millimetres (`unit="millimeter"`), so exported `.3mf` meshes and spatial selectors share the same coordinate frame with zero axis conversion. 3MF Core also permits micron, centimeter, inch, foot, and meter model units. `inspect_3mf()` converts each object's local mesh bounds to millimetres in `bbox_mm`, retains the original `unit` label (defaulting to millimeter when omitted), and raises `ValueError` for unsupported units. It does not apply component or build placement transforms.
- **Rigid placement transforms ($T$) vs. scaling:** When a slicer re-orients or translates a part by rigid transform $T$ onto the build plate, it transforms all selector points, axes, and load vectors by $T$.
- **Scale-invalidation check (avoid rotation false positives):** Because `geometry_ref.bbox_mm` stores the untransformed local axis-aligned bounding box, a valid rigid Z rotation (e.g. rotating a long beam 45° diagonally during auto-arrange) can change the *world* AABB by up to $\sqrt{2} - 1$ (~41.4%) with zero scaling. Slicers must compare `geometry_ref.bbox_mm` against the **untransformed local mesh extents prior to applying placement rotation $T$** (or compare rotation-invariant metrics such as mesh volume or oriented bounding-box extents) before emitting a > 1% scale warning while `tolerances.baked_in == true`.

## Supported Carriers & Integrity Hashing

All carriers transmit the exact same UTF-8 JSON document (`allow_nan=false`):

| Carrier | Location | `geometry_ref.source_sha256` target | Role |
|---|---|---|---|
| **3MF (Primary slicer format)** | `Metadata/manufacturing_intent.json` inside `.3mf` ZIP (+ optional `Metadata/source.step`) | SHA-256 of `Metadata/source.step` when bundled (`--embed-step`); `null` when no STEP companion is bundled (never hashes the outer `.3mf` archive itself, which would be self-referential) | Self-contained mesh + intent (and optional exact B-Rep) readable by any slicer without OCCT; standard slicers ignore unknown `Metadata/` entries. |
| **STEP (Secondary CAD format)** | Fenced ISO 10303-21 comment `/* MANUFACTURING_INTENT_V1_BEGIN ... MANUFACTURING_INTENT_V1_END */` immediately before `DATA;` | `null` (self-contained file) | Exact B-Rep + plain-text intent. Any `*/` inside JSON strings is escaped as `\u002a/` so ISO 10303-21 comments never terminate early. Readers stop scanning at top-level `DATA;`. |
| **Sidecar / Manifest** | `<model_stem>.intent.json` (and `manifest.json["manufacturing_intent"]` in `design_build.py`) | SHA-256 of `Metadata/source.step` when paired with a `--embed-step` `.3mf`, or SHA-256 of the sibling `.stl` geometry file (`null` when unhashed) | Easy human override and fallback for `.stl` files. |

### Multi-Body `.3mf` Assemblies

When an exported `Solid` contains multiple disconnected solids (`solid.solid_count > 1`), `export_3mf()` and `design_build.py` split it via `Solid.solids()` into separate named `<object>` meshes (matching `intent.part.bodies[i].name` when aligned, otherwise `<name>_1`, `<name>_2`, ...) and group them under a single 3MF Core `<components>` assembly parent (`<build><item objectid="assembly" /></build>`). Grouping under `<components>` keeps sub-bodies rigidly locked in their assembled coordinates during bed-drop and `--arrange` while still exposing each child `<object>` for per-body extruder/AMS/material overrides. `design_build.py` also assigns distinct per-body `<basematerials>` colors (keyed by `BodySpec.role` with a deterministic fallback palette) to visually separate bodies in slicer viewports.

- **Ordering & count contract:** `part.bodies[i]` relies on `Solid.solids()` iteration order matching the declared `part.bodies` sequence. If a non-empty `part.bodies` declaration disagrees with the exported `solid_count`, `tessellate_solid_parts()` emits a `UserWarning` and falls back to sequential names (`<name>_1`, `<name>_2`, ...) rather than silently misaligning body selectors; skipping an empty sub-solid during tessellation also emits a `UserWarning`.
- **OrcaSlicer `<components>` child-name quirk (verified on OrcaSlicer `v2.5.4`):** OrcaSlicer imports all `<components>` children as distinct `<part>` volumes inside one composite `<object>` and preserves their Z stacking and alignment across `--arrange 1`, **but** its generic 3MF importer ignores child `<object name="...">` strings and writes sequential part names derived from the parent assembly in `Metadata/model_settings.config` (e.g. `part id="1"` -> `name="DualMount"`, `source_volume_id="0"`; `part id="2"` -> `name="DualMount_2"`, `source_volume_id="1"`). Downstream slicer bridges resolving `BodySelector(name)` or `BodySpec.material_override` must therefore correlate `part.bodies[i]` by `<components>` child order / `source_volume_id` index (or populate `Metadata/model_settings.config` pre-slice), while `vibe-cading` keeps its `.3mf` output strictly slicer-neutral 3MF Core.

### Downstream `.gcode.3mf` Provenance Preservation

Mainstream slicers (including OrcaSlicer `v2.5.4`) import `.3mf` archives produced by `pack_3mf_bytes()` cleanly, **but** slicer `--export-3mf` / project-save steps typically strip unknown `Metadata/*` entries and `--arrange` translates/rotates part coordinates. Downstream `.gcode.3mf` / intelligent-slicer writers should preserve `Metadata/manufacturing_intent.json` on output and record (or apply) the bed placement transform $T$ so provenance and spatial selectors remain valid end to end.

### Discovery Precedence

`discover_intent(model_path, explicit_intent_path=...)` resolves in strict order:

1. Explicit `--intent <path>`
2. Sibling `<model_stem>.intent.json`
3. Embedded `Metadata/manufacturing_intent.json` (`.3mf`) or `MANUFACTURING_INTENT_V1` header comment (`.step` / `.stp`)

## Zero Double-Compensation (`tolerances`)

`ToleranceContract` maps directly onto [`ToleranceProfile`](print-tolerances.md) (`free` / `slip` / `press` × `radial_mm` / `axial_mm` / `slot_mm`):

- **XY contour / hole compensation (`xy_compensation_policy`):**
  - `baked_in: true`, `xy_compensation_policy: "preserve_zero"` — clearances are already modeled into geometry; slicers must keep global XY hole/contour compensation at `0 mm` and warn if the target printer/filament profile diverges from `profile_name` / `grades`.
  - `baked_in: false`, `xy_compensation_policy: "slicer_managed"` — nominal CAD geometry; slicer applies calibrated XY clearances.
  - `xy_compensation_policy: "delta_only"` — opt-in warn-first mode reporting the numeric delta between baked-in grades and the target profile (global XY offsets cannot safely adjust asymmetric axial Z or narrow-slot clearances).
- **First-layer elephant-foot compensation (`elephant_foot_relief_modeled`):**
  - `elephant_foot_relief_modeled: true` — bottom-edge mating chamfers are already modeled in CAD; slicers **must force `elefant_foot_compensation = 0`** (overriding stock defaults such as `0.15 mm` or user `0.3 mm` presets) to prevent double chamfer erosion.
  - `elephant_foot_relief_modeled: false` — slicer may apply its standard first-layer elephant-foot compensation.
- **Multi-profile composite builds:** When a model reads more than one distinct `ToleranceProfile` during construction, `tolerances` records the primary profile (`observed_reads[0]`), `export.py` emits a `stderr` warning, and all observed profiles are preserved in `extensions["x-vibe-cading"]["profiles_observed"]`.

## Practical FDM `SlicingHints` & `INFILL_PATTERNS`

In addition to `max_nozzle_mm`, `layer_height_mm`, `supports`, `seam_policy`, `wall_generator`, and `cooling_note`, `SlicingHints` provides these practical FDM workflow controls (optional fields omitted when unset):

- `wall_order` — use `"inner_outer"` (paired with the `precise_wall` constraint rule, never `"outer_inner"` or `outer_walls_first`) on bodies with unsupported overhangs or 45° slopes when `supports.policy == "none"` so overhang perimeters anchor to inner walls first.
- `max_volumetric_speed_mm3_s` (`> 0`) — volumetric flow cap (maps to `filament_max_volumetric_speed`, e.g. `~3 mm³/s` for soft TPU).
- `avoid_crossing_walls` (`bool`) — minimize travel crossings over open walls/teeth/flexures (maps to `reduce_crossing_wall`).
- `print_sequence` (`"by_layer" | "by_object"`) — per-object vs. per-layer ordering for multi-part flexible or tall builds.
- `scarf_seam` (`"auto" | "prefer" | "forbid"`) — explicitly allow or forbid tapered scarf seams: set `"forbid"` (with `seam_policy: "aligned"` or `"rear"`) on fine gear/timing-belt teeth, PETG parts, and small-diameter cylinders (`< 15 mm` OD) where external scarf ramps starve PETG into pitted bands or torn seams.

`StructuralIntent.preferred_infill_patterns` accepts: `aligned_rectilinear`, `concentric`, `crosshatch`, `cubic`, `adaptive_cubic`, `grid`, `gyroid`, `honeycomb`, `lightning`, `rectilinear`, `triangles`.

## CLI Usage

```bash
# Primary slicer format: .3mf with embedded Metadata/manufacturing_intent.json
python3 vibe_cading/tools/export.py --preset technic_beam_5stud --format 3mf --out tmp/exports/beam.3mf

# Bundle exact B-Rep inside the .3mf (Metadata/source.step + geometry_ref.source_sha256) + sibling .intent.json
python3 vibe_cading/tools/export.py --preset technic_beam_5stud --format 3mf --embed-step --intent-sidecar --out tmp/exports/beam.3mf

# Secondary CAD format: .step with fenced MANUFACTURING_INTENT_V1 header comment
python3 vibe_cading/tools/export.py --preset technic_beam_5stud --format step --out tmp/exports/beam.step

# Offline sandbox runner (.3mf + embedded STEP + sidecar + manifest["manufacturing_intent"])
python3 vibe_cading/tools/design_build.py --design vibe_cading.mechanical.enclosures.cable_clip.CableClip --allow-legacy --formats 3mf,step --embed-step --intent-sidecar --out tmp/out
```

Pass `--no-intent` to `export.py` to emit bare `.3mf` or `.step` geometry without embedded metadata.

## Python Export Usage

Unlike `export.py` and `design_build.py`, direct Python `export_3mf()`, `Solid.export_3mf()`, and `Assembly.export_3mf()` calls default to `intent=None` and do not auto-embed metadata (nor read a model's `manufacturing_intent()` hook — read any existing hook first with `vibe_cading.design.protocol.get_manufacturing_intent(instance)`). Synthesize `intent=` with `vibe_cading.design.intent.synthesize_intent()` (passing `declared=ManufacturingIntent(...)` for part- or body-specific structural, orientation, tolerance, and slicing rules, with `PartIdentity(..., bodies=asm.to_body_specs())` on assemblies), pass `intent=` + `embed_step=True`, and verify round-trip metadata via `extract_intent_from_3mf(path)`. See [`vibe/commands/export.md`](../vibe/commands/export.md) for a minimal runnable pattern.
