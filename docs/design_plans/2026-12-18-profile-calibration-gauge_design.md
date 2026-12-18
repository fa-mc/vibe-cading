# Design: All-in-One Profile Calibration Gauge (`ProfileCalibrationGauge`)

## Meta
- **Date**: 2026-12-18
- **Requirements ref**: User request — one compact calibration model that calibrates all `ToleranceProfile` knobs using an M3 socket-head screw by default, 1-stage coarse by default with optional Stage 2 fine (`0.05 mm` step), and an opt-in `include_slot` row (off by default in repo, on for personal calibration).
- **Track**: Everyday Part / Feature (Track 2)
- **Pre-code independent review**: N/A (everyday part / feature; fresh-context PR review runs post-implementation)

---

## Objective

Provide a single printable calibration block (`ProfileCalibrationGauge`) and matching `calibrate.py` workflow that calibrates all three radial fit grades (`press.radial`, `slip.radial`, `free.radial`) plus `axial` with one M3 socket-head cap screw in a single coarse print (default), with an optional Stage 2 fine zoom-in (`0.05 mm` step) and an opt-in `include_slot=True` row for Lego Technic `slip.slot`.

## Architecture / Approach

### Approach chosen
Add `ProfileCalibrationGauge` under `vibe_cading/mechanical/calibration/profile_calibration_gauge.py` (re-exported lazily from `vibe_cading/mechanical/calibration/__init__.py` and `vibe_cading/mechanical/__init__.py` as appropriate) with a `fine_stage(...)` classmethod for optional Stage 2 refinement, plus a `profile` (all-in-one) subcommand mode on `vibe_cading/tools/calibrate.py`.

1. **Row(s) 1 (+Y, M3 radial through-holes — calibrates `press.radial`, `slip.radial`, `free.radial`):**
   - Stage 1 default (updated per user decision for single-print FDM precision): 16 vertical cylindrical through-holes from `2.80` to `3.55 mm` in `0.05 mm` steps (`0.025 mm` radial step), split cleanly into two 8-hole rows (`2.80..3.15 mm` tight row for `press`/`slip`; `3.20..3.55 mm` loose row for `free`; `radial_pitch = 8.5 mm`), engraved with their diameters above each row.
   - Tested with one M3 screw shank (`METRIC_SIZES["M3"]["major"] = 3.00 mm`, `clearance = 3.20 mm`):
     - `press.radial = (D_press - 3.00) / 2` (firm thumb-press, zero wobble)
     - `slip.radial = (D_slip - 3.00) / 2` (smooth slide, zero play)
     - `free.radial = (D_free - 3.20) / 2` (drops/slides freely with zero thread drag)
2. **Row 2 (-Y, M3 socket-head counterbore sweep — calibrates `axial`):**
   - Stage 1 default: 5 top-entry counterbored pockets sweeping `axial_offsets = (0.00, 0.10, 0.20, 0.30, 0.40)` (`axial_pitch = 12.0 mm`), engraved `Z+0.00` .. `Z+0.40`.
   - Each pocket has a generous `6.10 mm` head bore (`socket_head_dia 5.5 + 0.60 mm`) and `3.80 mm` through-shank bore (`clearance 3.2 + 0.60 mm`) so radial walls never bind, with exact floor depth `3.00 + axial` mm from the top face (`Z = depth - (3.00 + axial)`). The first pocket where the M3 SHCS head sits flush with the top face directly gives `axial`.
3. **Optional Row 3 (`include_slot: bool = False` — Lego Technic `+` cross-slot sweep for `slip.slot`):**
   - Default `False` so the default repo gauge requires only an M3 screw and reads **no** `ToleranceProfile` (100% profile-independent geometry).
   - When `include_slot=True`, appends 5 `+` cross through-holes (`slot_offsets = (0.00, 0.05, 0.10, 0.15, 0.20)`, `slot_pitch = 11.0 mm`, engraved `S+0.00` .. `S+0.20`) cut using the production `TechnicAxleHole` cutter (including `DEFAULT_CONCAVE_RADIUS = 0.3 mm`, avoiding dog-bone tangent slivers and testing exact production cross-hole geometry) at fixed `slot_slip_radial` (explicit float or resolved from `profile.slip.radial`).
4. **Optional Stage 2 (`ProfileCalibrationGauge.fine_stage(...)`):**
   - Generates a compact deduplicated fine-granularity block (`step = 0.05 mm`, `half_span = 2` → ±`0.10 mm` around each Stage 1 pick; supports `step = 0.025 mm` with automatic `.3f` labels for high-res nozzles/resin/CNC) for any subset of radial centers, axial center, and (if `include_slot=True`) slot center.

### Coordinate system
- **Origin `(0, 0, 0)`:** Block XY centroid sits at `(0, 0)`; bottom face lies flat on the `Z = 0` print bed; block extrudes upward to `Z = depth` (`8.0 mm`).
- **Orientation:** Symmetric rectangular gauge plate laid flat on `Z = 0` with all holes, counterbores, and optional cross-slots parallel to Z and engraved labels on the top (`+Z`) face — matching the existing `MThreeClearanceGauge`, `MThreeNutPocketGauge`, and `AxleHoleGauge` convention.

### Visual contract (CAD tasks)

![Design preview — iso_ne](../../visual_contracts/2026-12-18-profile-calibration-gauge_design_iso_ne.svg)

![Design preview — top](../../visual_contracts/2026-12-18-profile-calibration-gauge_design_top.svg) ![Design preview — front](../../visual_contracts/2026-12-18-profile-calibration-gauge_design_front.svg)

*(Rendered with `include_slot=False, labels=False` per visual-contract determinism rules; shaded labelled PNG sheets for both default `75.05 × 48.0 × 8.0 mm` and `include_slot=True` `75.05 × 63.0 × 8.0 mm` were verified visually.)*

### Alternatives rejected
- **Dog-bone corner reliefs on Row 3 (`AxleCrossHoleGauge` style):** Prototype failed `dfam_check.py` C3 (`min wall = 0.0005 mm` tangent pinch) and C3b (`20` tiny `Ø 0.70 mm` cylinders). Using the production `TechnicAxleHole` cutter (`concave_radius = 0.3 mm`) passed `dfam_check.py` cleanly (0 C3/C3b failures) and tests the exact geometry real Technic parts print.
- **Replacing existing standalone gauges (`MThreeClearanceGauge`, `MThreeNutPocketGauge`, `AxleHoleGauge`):** Rejected to preserve backwards compatibility for existing `calibrate.py` callers and tests; the unified gauge is additive.
- **Downward-opening counterbores for `axial`:** Rejected because downward-opening pockets create unsupported overhangs/bridges (OH5) and require flipping the gauge to test; top-entry counterbores print 100% support-free and test flush head seating directly from the labelled top face.

## Dimension Table

| Dimension | Value | Source |
|---|---|---|
| Block thickness (`depth`) | `8.0 mm` (40 × `0.2 mm` layers) | Matches `MThreeClearanceGauge` / 1 stud unit; leaves ≥ `4.60 mm` floor below deepest counterbore |
| Envelope (default, `include_slot=False`) | `75.05 × 48.0 × 8.0 mm` | 2×8 radial rows (`7 × 8.5 + 3.55 + 12.0 = 75.05 mm`) + axial row (`2 × 13 + 16 + 6 = 48.0 mm`) |
| Envelope (`include_slot=True`) | `75.05 × 63.0 × 8.0 mm` | Adds Row 3 (`+15.0 mm` Y) for 5 Technic cross-slots + label band |
| Vertical corner chamfer | `1.0 mm` | Clean handling; bottom edges stay sharp on `Z = 0` (DfAM B3) |
| Row 1–2 radial sweep (Stage 1) | `2.80 .. 3.55 mm` (step `0.05 mm`, 16 holes as 2×8) | Brackets M3 `major = 3.00 mm` & `clearance = 3.20 mm` at practical FDM resolution (`0.025 mm` radial) |
| Row 1 hole pitch / min wall | `8.5 mm` / `4.95 mm` min ligament | ≥ 11 × extrusion width (`e = 0.45 mm`, DfAM M1) |
| Row 2 axial sweep (Stage 1) | `0.00 .. 0.40 mm` (step `0.10 mm`, 5 pockets) | Covers shipped `axial = 0.20 mm` ± `0.20 mm` |
| Row 2 head bore / shaft bore | `6.10 mm` / `3.80 mm` | `M3 socket_head_dia (5.5) + 0.60` & `clearance (3.2) + 0.60` (zero radial binding during axial flush check) |
| Row 2 recess depth | `3.00 + axial` mm (`3.00 .. 3.40 mm`) | `METRIC_SIZES["M3"]["socket_head_h"] = 3.0 mm` (`constants.py`) |
| Row 3 slot sweep (`include_slot=True`) | `0.00 .. 0.20 mm` (step `0.05 mm`, 5 cross-holes) | Brackets shipped `fdm_standard` (`0.10`) and `petg` (`0.15`) `slip.slot` via `TechnicAxleHole` |
| Stage 2 fine step | `0.05 mm` (`half_span = 2` → ±`0.10 mm`) | User specification |
| Label engraving | `engrave_depth = 0.6 mm`, `fontsize = 2.4 mm`, `z = depth - engrave_depth/2` | Matches `MThreeClearanceGauge` / `cq_utils.engraved_labels` (DfAM M4) |

## Special Considerations

### DfAM-FDM Review (`vibe/skills/dfam-fdm/SKILL.md`, defaults `n=0.4`, `e=0.45`, `h=0.2`, `θ_max=45°`, `L_bridge=10 mm`)
- **Orientation (O1–O3):** Flat on `Z = 0`, all hole/pocket/slot axes vertical (+Z) for maximum XY roundness and zero supports.
- **Overhangs & bridges (OH1–OH5):** Zero downward-facing overhangs (`0.0 mm²`), zero bridges (`0`). Counterbores open upward (+Z) so floors are upward-facing.
- **Minimum features (M1–M4):** Minimum inter-hole wall `4.95 mm` (Row 1), `5.90 mm` (Row 2), `~5.9 mm` (Row 3) — all well above `4e = 1.8 mm`. Engraved text `0.6 mm` deep (3 layers) at `2.4 mm` height on top face.
- **First layer (B1–B3):** Full flat bed contact (`~2,900 mm²` default), no fillets on `Z = 0` edges; users insert hardware from the top (`+Z`) face so first-layer elephant's foot does not bias fit readings.
- **Verification:** `dfam_check.py --params labels=false` returned **PASS** on both default (`solids=1, C1=0.0 mm², C2=0, C3=0, C3b=26/0, C5=0`) and `include_slot=True` (`solids=1, C1=0.0 mm², C2=0, C3=0, C3b=31/0, C5=0`). Counterbore floor heights `5.00, 4.90, 4.80, 4.70, 4.60 mm` (`3.00 .. 3.40 mm` recess depths) were verified via classifier probes and `section_slicer.py`. *(C4 layer-grid advisory at `4.7, 4.9 mm` reflects `0.10 mm` axial steps on a `0.20 mm` layer grid; standard 0.20 mm layers quantize half-layer Z steps — documented in the class docstring and `docs/print-tolerances.md`.)*

## Data & Interface Contracts

- **`ProfileCalibrationGauge` (`vibe_cading/mechanical/calibration/profile_calibration_gauge.py`):**
  - Implements `PartProtocol` (read-only `.solid -> Solid`, single-solid invariant `assert result.solid_count == 1`).
  - `__init__(radial_diameters=..., axial_offsets=..., include_slot=False, slot_offsets=..., slot_slip_radial=None, profile=None, depth=8.0, radial_pitch=8.5, axial_pitch=12.0, slot_pitch=11.0, max_radial_cols=8, engrave_depth=0.6, labels=True)`:
    - Validates non-empty sequences, positive diameters/depth, non-negative axial/slot offsets, non-overlapping pitches (`pitch > max_dia + 1.0`), and `depth > M3_SHCS_HEAD_H + max(axial_offsets) + 1.0`.
    - Only calls `resolve_profile(profile)` when `include_slot=True` and `slot_slip_radial is None` (keeps default `include_slot=False` strictly profile-independent).
  - `@classmethod fine_stage(cls, radial_centers=(), axial_center=None, slot_center=None, step=0.05, half_span=2, include_slot=False, ...) -> ProfileCalibrationGauge`:
    - Builds deduplicated, sorted sweeps around the Stage 1 pick(s) at `step = 0.05 mm` (clamping `axial_offsets` / `slot_offsets >= 0.0`).
- **CLI integration (`vibe_cading/tools/calibrate.py`):**
  - `profile` mode (keeping existing `all`/`free`/`press`/`slip` 100% backwards-compatible) prompts for (or takes `--press-diameter`, `--slip-diameter`, `--free-diameter`, `--axial`, and optional `--slot`), shows a before/after preview, emits fresh-profile `0.0` defaults and `slip.slot` safety notes when applicable, and atomically writes all measured fields into the resolved `print_profiles_user.json` in one pass.

## Implementation Plan
- [x] **T1** – Implement `ProfileCalibrationGauge` (+ `fine_stage()` factory and AGPLv3 header) in `vibe_cading/mechanical/calibration/profile_calibration_gauge.py` and re-export lazily from `vibe_cading/mechanical/calibration/__init__.py`.
- [x] **T2** – Regenerate `visual_contracts/2026-12-18-profile-calibration-gauge_design_{iso_ne,top,front}.svg` from the implemented class via `preview.py` (`labels=False`) and register them in `visual_contracts.toml`.
- [x] **T3** – Add unified multi-knob calibration support (`profile` mode with `--press-diameter`, `--slip-diameter`, `--free-diameter`, `--axial`, optional `--slot`) in `vibe_cading/tools/calibrate.py` while keeping all existing subcommands (`all`, `free`, `press`, `slip`) untouched.
- [x] **T4** – Add unit tests (`tests/mechanical/test_profile_calibration_gauge.py` and `tests/tools/test_calibrate.py`) covering geometry dimensions, counterbore floor Z positions, single-solid topology, profile-independence when `include_slot=False`, `include_slot=True` cross-slot geometry, `fine_stage()` deduplication, and `calibrate.py` atomic multi-knob writes.
- [x] **T5** – Run local validation (`flake8`, static/isolation/doc-link checks, `dfam_check.py`, `check_visual_contract_freshness.py`, pytest), attempt live OCP viewer push (no viewer server listening on port 3939; shaded VTK PNG sheets inspected), and export personal `include_slot=True` STEP/STL for the user's `bambu_p1s__tpu72d` calibration.

## Tests

| # | Test description | Expected assertion & falsifier | File / location |
|---|---|---|---|
| 1 | Default topology & envelope (`include_slot=False`) | `solid.solid_count == 1`, bbox matches `75.05 × 48.0 × 8.0 mm`; fails if booleans split solid or omit row | `tests/mechanical/test_profile_calibration_gauge.py` |
| 2 | Axial counterbore floor Z & top-entry direction | Section/probe confirms material absent above `floor_z = depth - (3.0 + ax)` inside `r < 3.0` and present below `floor_z` inside `1.95 < r < 3.0`; fails if recess extruded +Z into air (`cad-pitfalls.md`) | `tests/mechanical/test_profile_calibration_gauge.py` |
| 3 | Default profile-independence | Volume and bbox identical under `PRINT_PROFILE=fdm_standard` vs `petg` when `include_slot=False`; fails if default constructor reads profile | `tests/mechanical/test_profile_calibration_gauge.py` |
| 4 | Opt-in `include_slot=True` geometry & profile sensitivity | `solid_count == 1`, bbox Y expands to `63.0 mm`, volume changes when `slot_slip_radial` changes; fails if Row 3 omitted or ignores `slot_slip_radial` | `tests/mechanical/test_profile_calibration_gauge.py` |
| 5 | `fine_stage()` deduplication & `0.05 mm` step | Adjacent Stage 1 picks `(2.90, 3.00)` with `step=0.05, half_span=2` yield sorted unique `(2.80, 2.85, 2.90, 2.95, 3.00, 3.05, 3.10)` and build cleanly; fails on duplicate/unsorted holes | `tests/mechanical/test_profile_calibration_gauge.py` |
| 6 | `calibrate.py` unified write + backwards compat | Atomic write updates `press.radial`, `slip.radial`, `free.radial`, `axial` (and optional `slip.slot`) in shared XDG file without clobbering sibling keys; fails if math wrong or XDG ignored | `tests/tools/test_calibrate.py` |
| 7 | Pre-merge representative-scale gate | Full `pytest tests/`, `flake8 .`, `check_visual_contract_freshness.py`, `dfam_check.py`, and all CI static/isolation checks pass | CI + local pre-merge |

## Success Criteria
1. One `ProfileCalibrationGauge()` print calibrates `press.radial`, `slip.radial`, `free.radial`, and `axial` using only an M3 socket-head screw; `include_slot=True` adds `slip.slot` on the same block.
2. `ProfileCalibrationGauge.fine_stage(...)` generates a `0.05 mm`-step Stage 2 gauge centered on Stage 1 picks.
3. Both default and `include_slot=True` variants pass `dfam_check.py` cleanly, visual contracts pass `check_visual_contract_freshness.py`, and all existing + new tests pass.

## Out of Scope
- Modifying or removing existing standalone gauges (`MThreeClearanceGauge`, `MThreeNutPocketGauge`, `AxleHoleGauge`, `AxleCrossHoleGauge`, `ToleranceGauge`).
- Registering `ProfileCalibrationGauge` in `build.toml` (requires separate explicit user approval per `INSTRUCTIONS.md` §6).

## Known Risks & Mitigations

| Risk | Mitigation |
|---|---|
| `M3` screw thread crests bite slightly differently than a smooth `3.00 mm` dowel for `press`/`slip` | Document using the smooth unthreaded shoulder if available (or consistent thread feel) and support Stage 2 `0.05 mm` zoom-in |
| Row 3 (`include_slot=True`) depends on `slip.radial` | Default `include_slot=False` stays profile-independent; when `include_slot=True`, accept explicit `slot_slip_radial` (or active `profile.slip.radial`) so Stage 2 can plug in the calibrated `slip.radial` |
| Font-dependent SVG drift in CI | Expose `labels: bool = True` via `cq_utils.engraved_labels`, register `visual_contracts.toml` rows with `labels = false` |

---

## Decisions & Notes
- 2026-12-18 (user): Keep `include_slot=False` as the repo default, enable `include_slot=True` for the user's personal TPU 72D calibration export; Stage 2 fine step = `0.05 mm`.

---

## Sign-Off

### Pre-Implementation Gates
- [x] **Pre-code Independent Reviewer** — N/A (Track 2 everyday part / feature)
- [x] **Human Design Gate** *(approved 2026-12-18 with 16-hole 2×8 `0.05 mm` Stage 1 update)*

### Implementation & Verification
- [x] All Implementation Plan tasks completed (`[x]`)
- [x] Visual contract SVG regenerated from implemented class & registered in `visual_contracts.toml`
- [x] Validation & tests passed — summary: `flake8`, 6 static/isolation/doc-link checks, `engine_api` valid (95 classes), `dfam_check.py --params labels=false` PASS (default + `include_slot=True`; `labels=false` avoids >7 min ray-casting over 21 engraved glyph solids), 45/45 visual contracts fresh, 145/145 targeted tests passed
- [ ] Live viewer push & screenshot proof confirmed *(attempted via `view.py --reset`: no `ocp_vscode` server listening on port 3939; shaded VTK PNG sheets visually verified)*

### Post-Implementation / PR Review
- [ ] **Independent Reviewer** (fresh-context PR diff review via `vibe/agents/reviewer.md`) — verdict:
- [ ] **Merged** —
