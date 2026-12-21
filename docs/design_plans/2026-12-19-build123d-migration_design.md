# Design: `build123d` Migration Plan (Waves 0–6)

## Meta
- **Date**: `2026-12-19`
- **Status**: `in-flight` (Waves 0–5)
- **Prior art**: [`2026-12-15-backend-agnostic-api_design.md`](2026-12-15-backend-agnostic-api_design.md)

## Objective
Migrate all library models, examples, and tests from `cadquery` (planned for deprecation) to native `build123d`, keeping the backend-neutral `vibe_cading.geometry.Solid` public boundary intact throughout.

## Transition Architecture

- **Dual-backend CI & Docker (Waves 1–5):**
  - `ci/test` and the default stage in `docker/Dockerfile` install `cadquery==2.8.0` (supplying `cadquery-ocp` with VTK) and layer `build123d==0.12.0` (`--no-deps`) plus `requirements-ci-build123d-deps.txt` on top (matching OCCT 7.9 ABI so VTK PNG tests, migrated `build123d` helpers, and unmigrated downstream CadQuery consumers coexist). Local dual-backend environments must follow the same recipe (see `README.md`) to avoid overwriting `cadquery-ocp` with `cadquery-ocp-novtk`.
  - `ci/test-build123d` and Docker `--target build123d` remain strictly zero-CadQuery (`VIBE_EXPECT_NO_CADQUERY=1`) and expand their coverage as each wave migrates.
- **Lazy-import isolation contract:**
  - Migrated modules import zero CAD kernels (`cadquery`, `build123d`, `OCP`) at module load time.
  - Geometry builders call `require_build123d(owner)` from `vibe_cading/_b123d_utils.py`, and every migrated module path is added to `LAYER_B_MODULES` in `vibe_cading/tools/check_backend_isolation.py`.
  - `vibe_cading/tools/design_build.py` recognizes `_b123d_utils` imports so migrated classes are tagged `"build123d"` even when `build123d` is already loaded.
- **Geometric equivalence gate:**
  - Before porting each wave, capture CadQuery baseline STEPs and metrics (`solid_count`, `volume`, `bbox`).
  - After porting, verify every case with `boolean_diff` (`vol_a_minus_b_mm3 < 1e-2`, `vol_b_minus_a_mm3 < 1e-2`, `jaccard > 0.9999`), bbox delta `< 1e-4 mm`, volume delta `< max(1e-3, 1e-4 * baseline_vol)`, and identical `solid_count` (explicitly documenting pre-existing CadQuery crashes such as `Keyhole`).

## Wave Breakdown

| Wave | Scope | Status |
|---|---|---|
| **Wave 1** | Dual-backend CI + `_b123d_utils.py` + 11 foundational `mechanical/` files (`holes.py`, `bearings.py`, `inserts.py`, `magnets.py`, `standoffs.py`, `enclosures/{knob,pcb_standoff,ventilation,zip_tie}.py`, `joints/{dovetail,snap_fit}.py`) + `examples/snap_fit_hook.py` | done |
| **Wave 2** | `mechanical/screws/*`, `mechanical/nuts/*`, `mechanical/hinge.py`, `mechanical/gears/*`, `examples/screw_cutter.py` | done |
| **Wave 3** | `lego/*`, `mechanical/calibration/*` | done |
| **Wave 4** | `rc/*`, `parts/arrma_vorteks_223s/motor_mount_plate.py` | done |
| **Wave 5** | `lego_adapters/*` (gated by geometry & kinematic tests; LDraw `reference_contracts.toml` rows retired) | done |
| **Wave 6** | Flip `pyproject.toml` default dependency to `build123d`, switch `docker/Dockerfile` default stage, migrate remaining CadQuery test fixtures, deprecate/retire `cq_utils.py`, update `build.toml` backend tags & docs | pending |

## Trade-offs & Notes
- Keeping `cq_utils.py` untouched until Wave 6 isolates churn from unmigrated consumers.
- Zero top-level classes in `vibe_cading/_b123d_utils.py` keeps `vibe_cading/engine_api.json` byte-stable across waves.
