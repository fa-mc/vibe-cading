# Manufacturing Intent Contract (`v1.0`)

A CAD-agnostic, slicer-agnostic metadata contract (`schema_version: "1.0"`) for transferring **design intent, baked-in tolerances, material requirements, build orientation, structural load paths, functional features, and advisory slicing hints** from CAD generators to an intelligent slicer.

## Schema & Reference Implementation

- **Pure-stdlib Python contract:** [`vibe_cading/design/intent.py`](../vibe_cading/design/intent.py) (zero `OCP`, `cadquery`, `build123d`, `trimesh`, or `manifold3d` dependencies).
- **Authoritative JSON Schema (Draft 2020-12):** [`vibe_cading/design/schemas/manufacturing_intent_v1.schema.json`](../vibe_cading/design/schemas/manufacturing_intent_v1.schema.json) (CI-verified byte-identical to `manufacturing_intent_json_schema()`, with Draft 2020-12 parity tests enforced in CI). Note that Python `ManufacturingIntent.from_dict()` additionally enforces cross-field and numeric invariants beyond JSON Schema syntax (non-zero axis/normal vectors, `min <= max` bounding/layer-height/temperature ordering, unique body/feature IDs, and strict non-float integer checks).
- **Opt-in model hook:** [`vibe_cading/design/protocol.py`](../vibe_cading/design/protocol.py) (`ManufacturingIntentProtocol`, `get_manufacturing_intent()`). Models declare either a `MANUFACTURING_INTENT` attribute or a `manufacturing_intent() -> ManufacturingIntent` method.
- **Pure-stdlib 3MF packer & reader:** [`vibe_cading/geometry/threemf.py`](../vibe_cading/geometry/threemf.py) (`pack_3mf_bytes`, `read_3mf_intent`, `read_3mf_source_step`, `inspect_3mf`).

## Coordinate Frame & Units

- All coordinates and dimensions are in millimetres (`mm`), degrees (`deg`), Celsius (`C`), and right-handed Z-up (`coordinate_frame: "cad_z_up_mm"`).
- 3MF Core also uses right-handed Z-up millimetres (`unit="millimeter"`), so `.3mf` meshes and spatial selectors share the same coordinate frame with zero axis conversion.
- When a slicer re-orients or translates a part by rigid transform $T$, it transforms all selector points and axes by $T$. If imported geometry differs from `geometry_ref.bbox_mm` by > 1% while `tolerances.baked_in == true`, the slicer should warn that baked-in clearances and selector coordinates are invalidated.

## Supported Carriers

All carriers transmit the exact same UTF-8 JSON document (`allow_nan=false`):

| Carrier | Location | Role |
|---|---|---|
| **3MF (Primary slicer format)** | `Metadata/manufacturing_intent.json` inside `.3mf` ZIP (+ optional `Metadata/source.step`) | Self-contained mesh + intent (and optional exact B-Rep) readable by any slicer without OCCT; standard slicers ignore unknown `Metadata/` entries. |
| **STEP (Secondary CAD format)** | Fenced ISO 10303-21 comment `/* MANUFACTURING_INTENT_V1_BEGIN ... MANUFACTURING_INTENT_V1_END */` immediately before `DATA;` | Exact B-Rep + plain-text intent. Any `*/` inside JSON strings is escaped as `\u002a/` so ISO 10303-21 comments never terminate early. Readers stop scanning at top-level `DATA;`. |
| **Sidecar / Manifest** | `<model_stem>.intent.json` (and `manifest.json["manufacturing_intent"]` in `design_build.py`) | Easy human override and fallback for `.stl` files. |

Discovery precedence (`discover_intent(model_path, explicit_intent_path=...)`):

1. Explicit `--intent <path>`
2. Sibling `<model_stem>.intent.json`
3. Embedded `Metadata/manufacturing_intent.json` (`.3mf`) or `MANUFACTURING_INTENT_V1` header comment (`.step` / `.stp`)

## Zero Double-Compensation (`tolerances`)

`ToleranceContract` maps directly onto [`ToleranceProfile`](print-tolerances.md) (`free` / `slip` / `press` × `radial_mm` / `axial_mm` / `slot_mm`):

- `baked_in: true`, `xy_compensation_policy: "preserve_zero"` — clearances are already modeled into geometry; slicers must keep global XY hole/contour compensation at `0 mm` and warn if the target printer/filament profile diverges from `profile_name` / `grades`.
- `baked_in: false`, `xy_compensation_policy: "slicer_managed"` — nominal CAD geometry; slicer applies calibrated XY clearances.
- `xy_compensation_policy: "delta_only"` — opt-in warn-first mode reporting the numeric delta between baked-in grades and the target profile (global XY offsets cannot safely adjust asymmetric axial Z or narrow-slot clearances).

## CLI Usage

```bash
# Primary slicer format: .3mf with embedded Metadata/manufacturing_intent.json
python3 vibe_cading/tools/export.py --preset technic_beam_5stud --format 3mf --out tmp/exports/beam.3mf

# Bundle exact B-Rep inside the .3mf (Metadata/source.step) + write sibling .intent.json
python3 vibe_cading/tools/export.py --preset technic_beam_5stud --format 3mf --embed-step --intent-sidecar --out tmp/exports/beam.3mf

# Secondary CAD format: .step with fenced MANUFACTURING_INTENT_V1 header comment
python3 vibe_cading/tools/export.py --preset technic_beam_5stud --format step --out tmp/exports/beam.step

# Offline sandbox runner (.3mf + optional embedded source.step & sidecar + manifest["manufacturing_intent"])
python3 vibe_cading/tools/design_build.py --design vibe_cading.mechanical.enclosures.cable_clip.CableClip --allow-legacy --formats 3mf,step --embed-step --intent-sidecar --out tmp/out
```

Pass `--no-intent` to `export.py` to emit bare `.3mf` or `.step` geometry without embedded metadata.
