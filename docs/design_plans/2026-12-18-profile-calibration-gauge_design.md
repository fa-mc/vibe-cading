# Design: All-in-One Profile Calibration Gauge (`ProfileCalibrationGauge`)

## Meta
- **Date**: 2026-12-18
- **Requirements ref**: User request — one compact calibration model that calibrates all `ToleranceProfile` knobs using an M3 socket-head screw by default, 1-stage coarse by default with optional Stage 2 fine (`0.05 mm` step), and an opt-in `include_slot` row (off by default in repo, on for personal calibration).
- **Track**: Everyday Part / Feature (Track 2)
- **Pre-code independent review**: N/A (everyday part / feature; fresh-context PR review runs post-implementation)

---

## Objective

Provide a single printable calibration block (`ProfileCalibrationGauge`) and matching `calibrate.py` workflow that calibrates all three radial fit grades (`press.radial`, `slip.radial`, `free.radial`) and verifies M3 socket-head flush axial seating with one M3 socket-head cap screw in a single print (default), with an optional Stage 2 fine zoom-in (`0.05 mm` radial/slot step, `0.20 mm` layer-aligned axial step) and an opt-in `include_slot=True` row for Lego Technic `slip.slot`.

## Architecture / Approach

### Approach chosen
Add `ProfileCalibrationGauge` under `vibe_cading/mechanical/calibration/profile_calibration_gauge.py` (re-exported lazily from `vibe_cading/mechanical/calibration/__init__.py` and `vibe_cading/mechanical/__init__.py` as appropriate) with a `fine_stage(...)` classmethod for optional Stage 2 refinement, plus a `profile` (all-in-one) subcommand mode on `vibe_cading/tools/calibrate.py`.

1. **Row(s) 1 (+Y, M3 radial through-holes — calibrates `press.radial`, `slip.radial`, `free.radial`):**
   - Stage 1 default (updated per user decision for single-print FDM precision): 16 vertical cylindrical through-holes from `2.80` to `3.55 mm` in `0.05 mm` steps (`0.025 mm` radial step), split cleanly into two 8-hole rows (`2.80..3.15 mm` tight row for `press`/`slip`; `3.20..3.55 mm` loose row for `free`; `radial_pitch = 8.5 mm`), engraved with their diameters above each row.
   - Tested with one M3 screw shank (`METRIC_SIZES["M3"]["major"] = 3.00 mm` or caliper-measured `--shank-diameter`, `clearance = 3.20 mm`):
     - `press.radial = (D_press - shank_d) / 2` (firm thumb-press, zero wobble)
     - `slip.radial = (D_slip - shank_d) / 2` (smooth slide, zero play)
     - `free.radial = (D_free - 3.20) / 2` (drops/slides freely with zero thread drag)
2. **Row 2 (-Y, M3 socket-head counterbore verification row — layer-aligned `axial` check):**
   - Stage 1 default: 4 top-entry counterbored pockets sweeping `axial_offsets = (0.00, 0.20, 0.40, 0.60)` (`axial_pitch = 12.0 mm`, 100% aligned to the `0.20 mm` FDM layer grid), engraved `Z+0.00` .. `Z+0.60`.
   - Each pocket has a generous `6.10 mm` head bore (`socket_head_dia 5.5 + 0.60 mm`) and `3.80 mm` through-shank bore (`clearance 3.2 + 0.60 mm`) so radial walls never bind, with exact floor depth `3.00 + axial` mm from the top face (`Z = 5.0, 4.8, 4.6, 4.4 mm`). Because ISO 4762 M3 heads run `2.86–3.00 mm` and top-entry counterbores do not measure downward-facing ceiling sag, this row serves as a flush-seating check at the shipped `0.20 mm` allowance; `calibrate.py profile` does not prompt for `axial` interactively and warns if an explicit `--axial` override is `< 0.20 mm`.
3. **Optional Row 3 (`include_slot: bool = False` — Lego Technic `+` cross-slot sweep for `slip.slot`):**
   - Default `False` so the default repo gauge requires only an M3 screw. Both `include_slot=False` and `include_slot=True` are **100% profile-independent** (never read `PRINT_PROFILE` or user profile files), so a single exported `.step` works universally for every printer and filament.
   - When `include_slot=True`, appends 5 `+` cross through-holes (`slot_offsets = (0.00, 0.05, 0.10, 0.15, 0.20)`, `slot_pitch = 11.0 mm`, engraved `S+0.00` .. `S+0.20`) cut using the production `TechnicAxleHole` cutter (including `DEFAULT_CONCAVE_RADIUS = 0.3 mm`, avoiding dog-bone tangent slivers and testing exact production cross-hole geometry) at fixed universal `slot_slip_radial = 0.05 mm` (overrideable explicitly for Stage 2). When `calibrate.py profile` receives `--slot` alongside a `slip.radial` differing from `r_built` (default `0.05 mm`, or `--slot-built-radial`), it auto-compensates `slip.slot = S + (r_built - r_new)` to preserve the approved `ARM_WIDTH` and warns about the `TIP_TO_TIP` shift.
4. **Optional Stage 2 (`ProfileCalibrationGauge.fine_stage(...)`):**
   - Generates a compact deduplicated fine-granularity block (`step = 0.05 mm` for radial/slot, `axial_step = 0.20 mm` for layer-aligned axial pockets, `half_span = 2` → ±`0.10 mm` radial/slot around each Stage 1 pick; supports `step = 0.025 mm` with automatic `.3f` labels for high-res nozzles/resin/CNC) for any subset of radial centers, axial center, and (if `include_slot=True`) slot center.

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
| Block thickness (`depth`) | `8.0 mm` (40 × `0.2 mm` layers) | Matches `MThreeClearanceGauge` / 1 stud unit; leaves ≥ `4.40 mm` floor below deepest counterbore |
| Envelope (default, `include_slot=False`) | `75.05 × 48.0 × 8.0 mm` | 2×8 radial rows (`7 × 8.5 + 3.55 + 12.0 = 75.05 mm`) + axial row (`2 × 13 + 16 + 6 = 48.0 mm`) |
| Envelope (`include_slot=True`) | `75.05 × 63.0 × 8.0 mm` | Adds Row 3 (`+15.0 mm` Y) for 5 Technic cross-slots + label band |
| Vertical corner chamfer | `1.0 mm` | Clean handling; bottom edges stay sharp on `Z = 0` (DfAM B3) |
| Row 1–2 radial sweep (Stage 1) | `2.80 .. 3.55 mm` (step `0.05 mm`, 16 holes as 2×8) | Brackets M3 `major = 3.00 mm` & `clearance = 3.20 mm` at practical FDM resolution (`0.025 mm` radial) |
| Row 1 hole pitch / min wall | `8.5 mm` / `4.95 mm` min ligament | ≥ 11 × extrusion width (`e = 0.45 mm`, DfAM M1) |
| Row 2 axial sweep (Stage 1) | `0.00 .. 0.60 mm` (step `0.20 mm`, 4 pockets) | Layer-aligned on `0.20 mm` grid; verifies shipped `axial = 0.20 mm` plus binding margins |
| Row 2 head bore / shaft bore | `6.10 mm` / `3.80 mm` | `M3 socket_head_dia (5.5) + 0.60` & `clearance (3.2) + 0.60` (zero radial binding during axial flush check) |
| Row 2 recess depth | `3.00 + axial` mm (`3.00 .. 3.60 mm`) | `METRIC_SIZES["M3"]["socket_head_h"] = 3.0 mm` (`constants.py`) |
| Row 3 slot sweep (`include_slot=True`) | `0.00 .. 0.20 mm` (step `0.05 mm`, 5 cross-holes) | Brackets shipped `fdm_standard` (`0.10`) and `petg` (`0.15`) `slip.slot` via `TechnicAxleHole` |
| Stage 2 fine step | `step = 0.05 mm` (radial/slot), `axial_step = 0.20 mm` (`half_span = 2`) | User specification + FDM layer-grid alignment |
| Label engraving | `engrave_depth = 0.6 mm`, `fontsize = 2.4 mm`, `z = depth - engrave_depth/2` | Matches `MThreeClearanceGauge` / `cq_utils.engraved_labels` (DfAM M4) |

## Special Considerations

### DfAM-FDM Review (`vibe/skills/dfam-fdm/SKILL.md`, defaults `n=0.4`, `e=0.45`, `h=0.2`, `θ_max=45°`, `L_bridge=10 mm`)
- **Orientation (O1–O3):** Flat on `Z = 0`, all hole/pocket/slot axes vertical (+Z) for maximum XY roundness and zero supports.
- **Overhangs & bridges (OH1–OH5):** Zero downward-facing overhangs (`0.0 mm²`), zero bridges (`0`). Counterbores open upward (+Z) so floors are upward-facing.
- **Minimum features (M1–M4):** Minimum inter-hole wall `4.95 mm` (Row 1), `5.90 mm` (Row 2), `~5.9 mm` (Row 3) — all well above `4e = 1.8 mm`. Engraved text `0.6 mm` deep (3 layers) at `2.4 mm` height on top face.
- **First layer (B1–B3):** Full flat bed contact (`~3,428 mm²` default), no fillets on `Z = 0` edges; users insert hardware from the top (`+Z`) face so first-layer elephant's foot does not bias fit readings.
- **Verification:** `dfam_check.py --params labels=false` returned **PASS** on both default (`solids=1, C1=0.0 mm², C2=0, C3=0, C3b=24/0, C4 off_grid=[], C5=0`) and `include_slot=True` (`solids=1, C1=0.0 mm², C2=0, C3=0, C3b=29/0, C4 off_grid=[], C5=0`). All 4 counterbore floor heights (`5.00, 4.80, 4.60, 4.40 mm`, recess depths `3.00 .. 3.60 mm`) sit cleanly on the `0.20 mm` FDM layer grid and are verified by unit classifier probes.

## Data & Interface Contracts

- **`ProfileCalibrationGauge` (`vibe_cading/mechanical/calibration/profile_calibration_gauge.py`):**
  - Implements `PartProtocol` (read-only `.solid -> Solid`, single-solid invariant `assert result.solid_count == 1`).
  - `__init__(radial_diameters=..., axial_offsets=..., include_slot=False, slot_offsets=..., slot_slip_radial=0.05, depth=8.0, radial_pitch=8.5, axial_pitch=12.0, slot_pitch=11.0, max_radial_cols=8, engrave_depth=0.6, labels=True)`:
    - Validates non-empty sequences, positive diameters/depth, non-negative axial/slot offsets, non-overlapping pitches (`pitch > max_dia + 1.0`), and `depth > M3_SHCS_HEAD_H + max(axial_offsets) + 1.0`.
    - Strictly profile-independent for both `include_slot=False` and `include_slot=True` (never imports or calls `resolve_profile`; uses fixed universal `DEFAULT_SLOT_SLIP_RADIAL = 0.05` unless overridden explicitly for Stage 2).
  - `@classmethod fine_stage(cls, radial_centers=(), axial_center=None, slot_center=None, step=0.05, axial_step=0.20, half_span=2, include_slot=False, slot_slip_radial=0.05, ...) -> ProfileCalibrationGauge`:
    - Builds deduplicated, sorted sweeps around the Stage 1 pick(s) at `step = 0.05 mm` for radial/slot and `axial_step = 0.20 mm` for layer-aligned axial pockets (clamping `axial_offsets` / `slot_offsets >= 0.0`).
- **CLI integration (`vibe_cading/tools/calibrate.py`):**
  - `profile` mode (keeping existing `all`/`free`/`press`/`slip` 100% backwards-compatible, and rejecting cross-mode flags with exit 2) prompts interactively for press/slip/free diameters and optional slot offset (or takes `--press-diameter`, `--slip-diameter`, `--free-diameter`, `--shank-diameter`, optional `--slot` / `--slot-built-radial`, and explicit opt-in `--axial`), compensates `slip.slot` when `slip.radial` changes vs. `r_built`, warns on `--axial < 0.20 mm`, emits accurate `_profile_from_nested` fresh-profile notes, and atomically writes all measured fields into the resolved `print_profiles_user.json` in one pass.

## Implementation Plan
- [x] **T1** – Implement `ProfileCalibrationGauge` (+ `fine_stage()` factory and AGPLv3 header) in `vibe_cading/mechanical/calibration/profile_calibration_gauge.py` and re-export lazily from `vibe_cading/mechanical/calibration/__init__.py`.
- [x] **T2** – Regenerate `visual_contracts/2026-12-18-profile-calibration-gauge_design_{iso_ne,top,front}.svg` from the implemented class via `preview.py` (`labels=False`) and register them in `visual_contracts.toml`.
- [x] **T3** – Add unified multi-knob calibration support (`profile` mode with `--press-diameter`, `--slip-diameter`, `--free-diameter`, `--shank-diameter`, `--slot`, `--slot-built-radial`, explicit opt-in `--axial`, and cross-mode flag validation) in `vibe_cading/tools/calibrate.py` while keeping all existing subcommands (`all`, `free`, `press`, `slip`) untouched.
- [x] **T4** – Add unit tests (`tests/mechanical/test_profile_calibration_gauge.py` and `tests/tools/test_calibrate.py`) covering geometry dimensions, counterbore floor Z positions, single-solid topology, strict `resolve_profile` non-invocation when `include_slot=False`, `include_slot=True` cross-slot geometry, `fine_stage()` deduplication, `slip.slot` arm-width compensation, explicit `--axial` warning, `--shank-diameter`, cross-mode flag rejection, and atomic multi-knob writes.
- [x] **T5** – Run local validation (`flake8`, static/isolation/doc-link checks, `dfam_check.py`, `check_visual_contract_freshness.py`, pytest), attempt live OCP viewer push (no viewer server listening on port 3939; shaded VTK PNG sheets inspected), and export personal `include_slot=True` STEP/STL for the user's `bambu_p1s__tpu72d` calibration.

## Tests

| # | Test description | Expected assertion & falsifier | File / location |
|---|---|---|---|
| 1 | Default topology & envelope (`include_slot=False`) | `solid.solid_count == 1`, bbox matches `75.05 × 48.0 × 8.0 mm`, 16 radial + 4 axial; fails if booleans split solid or omit row | `tests/mechanical/test_profile_calibration_gauge.py` |
| 2 | Axial counterbore floor Z & top-entry direction | Section/probe confirms material absent above `floor_z = depth - (3.0 + ax)` inside `r < 3.0` and present below `floor_z` inside `1.95 < r < 3.0`; fails if recess extruded +Z into air (`cad-pitfalls.md`) | `tests/mechanical/test_profile_calibration_gauge.py` |
| 3 | Default profile-independence | Monkeypatching `resolve_profile` to raise `AssertionError` still constructs `ProfileCalibrationGauge(labels=False)` cleanly; fails if default constructor reads profile | `tests/mechanical/test_profile_calibration_gauge.py` |
| 4 | Opt-in `include_slot=True` geometry & profile sensitivity | `solid_count == 1`, bbox Y expands to `63.0 mm`, volume changes when `slot_slip_radial` changes; fails if Row 3 omitted or ignores `slot_slip_radial` | `tests/mechanical/test_profile_calibration_gauge.py` |
| 5 | `fine_stage()` deduplication & layer-aligned axial step | Adjacent Stage 1 picks `(2.90, 3.00)` with `step=0.05, axial_step=0.20, half_span=2` yield sorted unique radial + layer-aligned axial `(0.0, 0.2, 0.4, 0.6)` and build cleanly; fails on duplicate/unsorted holes or off-grid axial defaults | `tests/mechanical/test_profile_calibration_gauge.py` |
| 6 | `calibrate.py` unified write, B1 slot compensation, B2 axial guard, cross-mode rejection | Atomic write updates `press/slip/free.radial`, compensates `slip.slot = S + (r_built - r_new)` with warning when `slip.radial` changes, omits axial from interactive prompts, warns on `--axial < 0.20`, supports `--shank-diameter`, rejects cross-mode flags with exit 2 | `tests/tools/test_calibrate.py` |
| 7 | Pre-merge representative-scale gate | Affected `pytest` suites, `flake8`, `check_visual_contract_freshness.py --backend cadquery`, `dfam_check.py`, and all CI static/isolation checks pass | CI + local pre-merge |

## Success Criteria
1. One `ProfileCalibrationGauge()` print calibrates `press.radial`, `slip.radial`, and `free.radial` and verifies M3 socket-head flush axial seating (`Z+0.00..Z+0.60`, layer-aligned) using only an M3 socket-head screw; `include_slot=True` adds `slip.slot` on the same block with `calibrate.py profile` arm-width compensation and `TIP_TO_TIP` shift warning when `slip.radial` changes in the same pass.
2. `ProfileCalibrationGauge.fine_stage(...)` generates a `0.05 mm`-step radial/slot (and `0.20 mm` layer-aligned axial) Stage 2 gauge centered on Stage 1 picks.
3. Both default and `include_slot=True` variants pass `dfam_check.py` with zero off-grid advisories (`C4 off_grid=[]`), visual contracts pass `check_visual_contract_freshness.py`, and all existing + new tests pass.

## Out of Scope
- Modifying or removing existing standalone gauges (`MThreeClearanceGauge`, `MThreeNutPocketGauge`, `AxleHoleGauge`, `AxleCrossHoleGauge`, `ToleranceGauge`).
- Registering `ProfileCalibrationGauge` in `build.toml` (requires separate explicit user approval per `INSTRUCTIONS.md` §6).

## Known Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Rolled 6g `M3` threads measure `2.874–2.980 mm` (under `3.00 mm` nominal), biasing `press`/`slip` tight; round-shank `press` differs from M3 hex nut `width_flats = 5.5 mm` | Document using the smooth unthreaded shoulder or passing caliper-measured `--shank-diameter`; document standalone `calibrate.py press` / `calibrate.py slip` as canonical for hardware-specific hex-nut / Lego axle fits |
| Row 3 (`include_slot=True`) couples `slip.slot` to build-time `slot_slip_radial` (`ARM_WIDTH = 1.83 + 2·r + 2·slot`, `TIP_TO_TIP = 4.80 + 2·r`) | Fixed universal `DEFAULT_SLOT_SLIP_RADIAL = 0.05 mm` keeps even `include_slot=True` 100% profile-independent across all printers/filaments; `calibrate.py profile` auto-compensates `slip.slot = S + (r_built - r_new)` (defaulting `r_built = 0.05`, overridable via `--slot-built-radial`) and warns that `TIP_TO_TIP` shifts, recommending a Stage 2 check at `slot_slip_radial = r_new` for critical Technic fits |
| ISO 4762 M3 head height (`2.86–3.00 mm`) biases top-entry counterbores toward `Z+0.00` and does not measure downward ceiling sag | Use layer-aligned `0.20 mm` steps (`0.00..0.60 mm`), omit axial from default interactive prompts, and warn when explicit `--axial < 0.20 mm` |
| Font-dependent SVG drift in CI | Expose `labels: bool = True` via `cq_utils.engraved_labels`, register `visual_contracts.toml` rows with `labels = false` |

---

## Decisions & Notes
- 2026-12-18 (user): Keep `include_slot=False` as the repo default, enable `include_slot=True` for the user's personal TPU 72D calibration export; Stage 2 fine step = `0.05 mm`.
- 2026-12-18 (PR #115 addendum): Upgraded engraved labels for reliable `0.4 mm` nozzle printing — `label_kind="bold"` and `label_fontsize=4.2 mm` (capped at `_LABEL_FONTSIZE_3DP_CAP = 3.2 mm` when any row requires 3-dp labels), raising glyph stem stroke width from `~0.22–0.24 mm` to `~0.75–0.81 mm` (`~0.57–0.62 mm` at the 3-dp cap). Moved `Z+` and `S+` prefixes to left row headers so per-feature markings stay compact, and widened pitches to `radial_pitch = 12.0 mm`, `axial_pitch = 13.0 mm`, `slot_pitch = 12.0 mm` (`margin_x = 7.0 mm`), giving updated envelopes `101.55 × 54.0 × 8.0 mm` (default) and `101.55 × 71.0 × 8.0 mm` (`include_slot=True`), matching the regenerated SVG contracts above.

---

## Sign-Off

### Pre-Implementation Gates
- [x] **Pre-code Independent Reviewer** — N/A (Track 2 everyday part / feature)
- [x] **Human Design Gate** *(approved 2026-12-18 with 16-hole 2×8 `0.05 mm` Stage 1 update)*

### Implementation & Verification
- [x] All Implementation Plan tasks completed (`[x]`)
- [x] Visual contract SVG regenerated from implemented class & registered in `visual_contracts.toml`
- [x] Validation & tests passed — summary: `flake8`, 6 static/isolation/doc-link checks, `engine_api` valid (95 classes), `dfam_check.py --params labels=false` PASS (`C4 off_grid=[]` on default and `include_slot=True`; `labels=false` avoids >7 min ray-casting over engraved glyph solids), 45/45 CadQuery visual contracts fresh, all affected pytest suites passed
- [ ] Live viewer push & screenshot proof confirmed *(attempted via `view.py --reset`: no `ocp_vscode` server listening on port 3939; shaded VTK PNG sheets visually verified)*

### Post-Implementation / PR Review
- [ ] **Independent Reviewer** (fresh-context PR diff review via `vibe/agents/reviewer.md`) — verdict:
- [ ] **Merged** —
