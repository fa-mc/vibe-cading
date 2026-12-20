# Reference: Orthographic Previews & STEP Reverse-Engineering

Read this reference before comparing a model against a reference drawing or image, or reverse-engineering a STEP/STL file. Core verification invariants live in [vibe/INSTRUCTIONS.md](../INSTRUCTIONS.md) §3.

---

## Asset Validation (`preview.py` & Reference Drawings)

Validate model geometry against reference drawings or images with:

```bash
python3 vibe_cading/tools/preview.py <module.path.ClassName>
python3 vibe_cading/tools/preview.py <model> --views top front left right bottom
python3 vibe_cading/tools/preview.py <model> --views iso_ne iso_sw
python3 vibe_cading/tools/preview.py --list-views
```

Outputs orthographic SVGs to `tmp/preview/` (git-ignored):

| File / View | Camera direction |
|---|---|
| `top` / `bottom` | ±Z (plan / underside) |
| `front` / `back` | ±Y (front / rear elevation) |
| `left` / `right` | ±X (side elevations) |
| `iso_ne/nw/se/sw` | 45° diagonals from above |
| `iso_bot_ne/nw/se/sw` | 45° diagonals from below |

Accepts `--params key=value ...` and `--out DIR`. For shaded visual inspection (when line-art SVGs are ambiguous), headless PNG rendering (`vibe_cading/tools/render_png.py`), offline 3D previews (`vibe_cading/tools/render_3d.py`), and automated DfAM checks (`vibe_cading/tools/dfam_check.py`) are also available.

**Purpose of SVG previews.** Orthographic SVGs are a visual comparison tool — not a standalone code correctness check. Do not read SVGs back to "validate" a model when no reference drawing is being compared.

**Axis-orientation grounding.** Whenever asserting a coordinate convention ("holes parallel to X", "mating face is +Z") from a reference, cite a specific visual source (drawing, photo, STEP coordinate metadata) and verify it constrains orientation — dimensional tables alone do not. For symmetric parts where orientation is arbitrary, choose the conventional viewing/print orientation (e.g. flat on `Z = 0`).

### When reference images or drawings are attached

**Step 0 — establish orientation before reading any numbers.** Do this for every view before extracting a single dimension:
1. **Identify the projection type:** orthographic (plan / front / side) or isometric / perspective.
2. **Locate asymmetric orientation cues:** find an unambiguous physical feature (gear shaft, cable connector, mounting holes, label text) and determine which real-world direction it implies. *(Example: an SG90 gear collar sits at the shaft end — if it is at the bottom of a side elevation, the servo is drawn upside-down.)*
3. **Establish the axis mapping:** map drawing `+X / +Y` to model axes and note any flips. *(Example: upside-down servo → drawing-down = model `+Z` toward collar; drawing-up = `Z = 0` connector end.)*
4. **Re-read every annotated dimension through that mapping** before comparing to constants. Stacked drawing dimensions top-to-bottom do not automatically map bottom-to-top in model Z. *(Example: stacked dims `4.3 / 2.4 / 4.2 / 17` from connector end gives tab bottom at `Z = 4.3 mm`, not `17 mm`.)*

**Steps 1–5:**
1. Choose views matching the reference projections (default `top front left`; add `right`/`back` for X/Y asymmetry, `bottom` for underside pockets/bosses, `iso_ne`/`iso_sw` for 3D features; use `all` only as a last resort).
2. Run `preview.py` immediately after building the model.
3. Read back each SVG (plain XML with mm-scale path coordinates).
4. Compare overall bounding box, feature positions, and holes against the reference.
5. Fix discrepancies in constants, rebuild, and re-run `preview.py` until matched.

---

## Reverse-Engineering from STEP / STL Files

When a reference STEP (or STL) file is provided, extract geometry programmatically before writing any model code.

### STEP Analysis Tools (`vibe_cading/tools/`; all except `section_slicer.py` and `step_preview.py` support `--json`)

| Tool | Purpose | Key flags |
|---|---|---|
| `step_summary.py` | Body count, topology counts, bounding box, volume, centre of mass | `--json` |
| `face_catalog.py` | Classify every face by surface type with geometry details | `--type Cylinder`, `--min-area`, `--summary` |
| `hole_finder.py` | Detect cylindrical holes & bosses; diameter, depth, axis, centre | `--grid 8`, `--type holes\|bosses` |
| `face_distances.py` | Perpendicular distances between parallel planar faces | `--axis Z`, `--unique`, `--max-dist` |
| `section_slicer.py` | Slice at planes, export 2D cross-section SVGs; `--report` prints edge table | `--axis Z --at 5 10`, `--sweep 3`, `--report` |
| `step_preview.py` | Orthographic SVG previews for STEP files | `--views top front left` |
| `boolean_diff.py` | Volume comparison via boolean `A − B` / `B − A` | `--model`, `--align-bbox`, `--export` |
| `surface_diff.py` | Two-sided **surface** deviation (works on STL/open meshes); region-scoped, station-ranked | `--region`, `--sweep`, `--ray`, `--worst`, `--json` |

### Workflow
1. Run `step_summary.py` first (envelope, body count, volume, coordinate orientation).
2. Run `step_preview.py --views iso_ne iso_sw` immediately after and inspect the SVGs before extracting dimensions (reveals rotationally symmetric features hidden in flat orthographics).
3. Run `face_catalog.py --summary`, then `--type Cylinder --min-area 5`.
4. Run `hole_finder.py` (with `--grid 8` for Lego alignment).
5. Run `face_distances.py --unique` for wall thicknesses and heights.
6. Run `section_slicer.py` whenever internal geometry (pockets, ribs, blind holes) is ambiguous.
7. Process features **large → small**: main body → tabs/flanges → bosses/collars → holes/chamfers.
8. Establish the explicit STEP-to-model coordinate mapping before comparing numbers.
9. Place all temporary analysis scripts under `tmp/`, never in the repo root.

### Choosing `boolean_diff.py` vs `surface_diff.py`
- **`boolean_diff.py`** — *how much* volume differs. Requires **watertight solids** on both sides (against an open mesh it returns all-zero / Jaccard 0 — a failed measurement, not a match). Use for STEP-vs-STEP or STEP-vs-model.
- **`surface_diff.py`** — *where* and *which way* surfaces differ. Operates on triangles (works on STL/mesh scans). Reports `reference → ours` (missing) and `ours → reference` (invented) separately. Use `--region` to isolate small features from bulk averaging, `--sweep` so data ranks the worst station, and `--ray` for raw crossings on open meshes. Refuses to score empty overlap (`InconclusiveRegion`), preventing false zero-diff claims.

### Per-Component Reference Conformance ([reference_contracts.toml](../../reference_contracts.toml))
A whole-part similarity score conflates unintended drift, deliberate deviation, and uncopied reference artifacts. Register per-component contracts (name, region AABB, model, reference, minimum agreement) in [reference_contracts.toml](../../reference_contracts.toml) and enforce via `vibe_cading/tools/check_reference_conformance.py`:
- Every `accepted_deviation` MUST state `what` and `why` (otherwise the checker rejects it). Give it a `region` to exclude its samples from scoring — that is what makes the exclusion load-bearing rather than a comment.
- An **open gap** is declared WITHOUT a `region`, so shortfalls keep counting against the score.
- `--update` may only ever RAISE a floor; lowering a floor requires a reviewed edit with written justification.
- Third-party references that are not committed report `SKIP WITH NOTICE` (contributor-local, never silent CI coverage).

### Feature Reconciliation (mandatory before `boolean_diff.py`)
Reconcile every significant feature (diameter ≥ 1 mm or area ≥ 5 mm²) from `hole_finder.py` and `face_catalog.py` against model code before running volume comparisons:
1. List every boss and hole (ignoring R < 0.5 or edge fillet/chamfer arcs).
2. Map each feature to a model method/constant, or mark `NOT MODELLED`.
3. Confirm coverage via a checklist (e.g. `✓ Main body → _main_body`, `✗ Gear boss R=2.5 → NOT MODELLED`) and implement any unmodelled features before volume diffing.

### Quantitative Volume Check
```bash
python3 vibe_cading/tools/boolean_diff.py reference.step module.ClassName --model --align-bbox
```
Reports volume delta, intersection, missing/extra material, and Jaccard similarity (`--export` writes residual STEPs). Volume delta < 1% indicates a good dimensional match; remaining sub-1% residuals are typically simplified fillets/chamfers.
