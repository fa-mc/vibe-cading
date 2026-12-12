# Design: Arrma Granite 20 mm Wing-Mount Spacer (`ArrmaGraniteWingSpacer`)
<!-- Filename: 2026-12-11-arrma-granite-wing-spacer_design.md -->

## Meta
- **Requirements ref**: User requests in this session (re-design the Arrma Granite 20 mm wing spacer from scratch for TPU 72D around `Wing_spacer_20mm_clean.STL`; add `2.5 × 4.5 mm` `+Z` Y-direction groove; mate symmetrically to dual `33.0 × 14.0 mm` wing-mount stand plates spaced `40.0 mm` apart over an open center span; open vertical Z-walls with regular flat-top hexagons whose top/bottom edges run parallel to `Y`)
- **Requester role**: User (via planner)
- **Date**: 2026-12-11
- **Dialog rounds**: 6

---

## Objective
Design a crack-resistant, support-free 20.0 mm Arrma Granite wing-mount spacer (`ArrmaGraniteWingSpacer`) for TPU 72D that mates flush onto dual `33.0 × 14.0 mm` stand plates at `40.0 mm` hole spacing, opens all vertical `Z` walls with a support-free **regular flat-top hexagon** honeycomb lattice (`30.0°` angled side walls, horizontal top/bottom edges parallel to `Y` on end lobes and parallel to the arm axes on the X-arms, 100% `0.20 mm` layer-grid aligned), preserves `20.00 mm` mating thickness with raised `Ø 7.00 × 2.00 mm` locating bosses and matching `Ø 7.10 × 2.20 mm` counterbores, cuts a recessed `2.50 × 4.50 mm` `+Z` Y-direction groove, and eliminates sharp stress risers and thin outer walls.

---

## Reference Reverse-Engineering & Stand Mating Analysis

Measurements extracted from `tmp/Wing_spacer_20mm_clean.STL` (3,768 triangles; `tmp/stl_analysis_report.md`) and user stand measurements:

| Feature | Reference / Stand Measurement | Disposition in `ArrmaGraniteWingSpacer` |
|---|---|---|
| Overall reference STL envelope | `53.74 × 33.40 × 35.87 mm`, volume `39,414.46 mm³` (`39.41 cm³`), area `8,528.16 mm²` | Replaced by `54.00 × 33.00 × 22.00 mm` honeycomb Open-X space-frame, volume **`22,981.37 mm³` (`22.98 cm³`, `-41.7%`)**, area `11,129.52 mm²` |
| Stand mating pads | Dual `33.0 × 14.0 mm` plates spaced `40.00 mm` apart | Matched with `14.00 × 33.00 mm` `R3.0 mm` end columns (`width = 54.0`, `height = 33.0`, `end_corner_radius = 3.0`) with solid `≥ 3.0 mm` top/bottom decks |
| Vertical Z-wall structure | Solid walls (`100%` filled) | **32-cell regular flat-top hexagon honeycomb**: 20 recessed end-lobe cells (`H = 3.20 mm`, `3`-outer + `2`-inner staggered columns, `2.60 mm` inner web, `1.60 mm` walls) + 12 stacked arm cells (`H = 2.40 mm`, 3 per X-arm) |
| Main spacer thickness (`Z` / hole axis) | **20.0000 mm** | Preserved as `thickness = 20.0` |
| Screw-hole centers & spacing | 2 holes at `(±20.00, 0.00)`, symmetric `±16.5 mm` fore-aft | Preserved as `hole_spacing = 40.0`, symmetric about `Y = 0` |
| Through-bore diameter | `Ø 3.000 mm` (under-size wedge fit) | Tolerance-derived M3 clearance (`Ø 3.50 mm` in `fdm_standard`) inside solid `≥ 2.65 mm` radial sleeve |
| Bottom / `-Z` counterbores | `Ø 7.10 mm × 2.20 mm` deep | Profile-driven `7.10 × 2.20 mm` counterbores with OH5(b) stepped bridge fully enclosed below `honeycomb_deck = 3.00 mm` |
| Top / `+Z` locating bosses | `Ø 7.00 mm × 2.00 mm` protrusion | Preserved as `boss_diameter = 7.0`, `boss_height = 2.0`, `boss_chamfer = 0.3` |
| Center underside foot & `+Z` twin ribs | Tapered `12 × 11 mm` foot + protruding ribs | Foot removed to clear empty center span; replaced ribs with recessed `2.50 × 4.50 mm` `+Z` Y-groove (`Z = 20.0 → 15.50 mm`) in `22.0 mm` hub spine |

---

## Coordinate System & Print Frame

Print frame **equals** model frame (DfAM O1, O2, B3, S1):

- **`Z = 0`**: Flat counterbore mating face resting directly on the FDM build plate (zero supports required).
- **`+Z`**: Spacer thickness (`0 → 20.0 mm`), screw-hole axis, and raised locating bosses (`20.0 → 22.0 mm`). Center Y-groove sits at `Z ∈ [15.50, 20.00] mm`.
- **`X = 0`**: Lateral symmetry plane running along the center indexing groove; mounting holes sit at `(±hole_spacing / 2, 0)`.
- **`Y = 0`**: Fore-aft symmetry plane centered along both `33.0 × 14.0 mm` stand pads (reversible front-to-back).

---

## Architecture / Approach

### Engineering Judgment & Self-Supporting Honeycomb Architecture
- **Open-X truss (`54.00 × 33.00 × 20.00 mm`, `34.05°` arms) with `22.0 mm` compact grooved hub spine:**
  - Ties both `33.0 × 14.0 mm` `R3` stand pads across the empty center gap with full-height `4.5 mm` (`10e`) X-arms (`window_fillet = 2.0 mm`, `arm_fillet = 2.0 mm`), eliminating overhanging center spans and avoiding unsupported `33 mm` cantilevered groove ears beyond the X-junctions (`center_spine_length = 33.0` also supported).
  - Center spine (`7.0 × 22.0 mm`) carries the `2.50 × 4.50 mm` `+Z` indexing groove (`0.3 mm` mouth bevel, twin `2.25 mm` = `5e` sidewalls, `15.50 mm` solid thickness under `groove_floor_z`).
- **Why Regular Flat-Top Hexagons (`30.0°` Side Walls + Top/Bottom Parallel to `Y`):**
  - Regular flat-top hexagons orient two flat horizontal edges along `Y` (end lobes) or the arm axis (`±34.05°` X-arms) while sloping all four angled side walls at exact **`30.0°` from vertical** (`nz = -0.500`), giving a `15°` DfAM overhang margin (`C1 = 0`) and clean isotropic geometry with zero vertical distortion.
  - Because each flat top edge is only `1.39–1.85 mm` wide (`<< L_bridge = 10.0 mm`) with `0` inner wires and solid `30°` side walls directly beneath both ends, it bridges cleanly in FDM TPU 72D, while snapping cell height `H` and wall pitch to multiples of `2 * layer_height = 0.40 mm` places every horizontal hex ceiling/floor onto the `0.20 mm` layer grid (`C4`).
- **Zone A — End-Column Staggered Flat-Top Honeycomb (5 cells × 4 lobes = 20 cells, `Z ∈ [3.60, 16.40] mm`):**
  - Pierces each `33 × 14 mm` lobe from the outer `X = ±27.0 mm` wall inward while keeping a continuous `honeycomb_web_thickness = 2.60 mm` (`5.8e`) inner solid web at `X = ±13.0 → ±15.6 mm` so the X-arm roots stay crack-free.
  - Staggers `3` outer cells (`Y = ±10.228`, `Z = 5.20, 10.00, 14.80`) and `2` inner cells (`Y = ±6.072`, `Z = 7.60, 12.40`) with `H = 3.20 mm` (`s = 1.848 mm` horizontal Y bridge) and uniform `1.60 mm` walls, maximizing solid mass around the `Ø 3.50 mm` bore sleeves, `Ø 7.10 mm` counterbores, and `≥ 3.00 mm` top/bottom decks.
- **Zone B — Diagonal Open-X Arm Stacked Flat-Top Honeycomb (3 cells × 4 arm spans = 12 cells at `thickness = 20.0`):**
  - Stacks `3` regular flat-top hexagons (`H = 2.40 mm`, `s = 1.386 mm` bridge along the `±34.05°` arm axis, `Z = 6.00, 10.00, 14.00 mm`, `1.60 mm` vertical webs) strictly inside the C3-verified shallow fillet tails of each `4.5 mm` X-arm (`C3 = 0` thin-wall hits).
- **Profile-driven mating fits & OH5(b) Stepped Bridging:**
  - `Ø 3.50 mm` M3 clearance bore, `Ø 7.10 × 2.20 mm` counterbore (`fdm_standard`), two-layer OH5(b) stepped bridge (`Z = 2.20 → 2.40` X-slot, `Z = 2.40 → 2.60` Y-square, `Z ≥ 2.60` circular bore).

### Alternatives Rejected
- **Regular `60°`-overhang pointy-top hexagons:** Failed DfAM C1 (`nz = -0.866`, `60° > 45°` overhang from vertical on every cell ceiling).
- **Vertically elongated `42°` pointy-top hexagons (`22.88 cm³`):** Passed DfAM C1–C6, but the non-regular stretched aspect ratio looked visually distorted compared to regular flat-top hexagons (`22.98 cm³`).
- **Solid Z walls (`enable_honeycomb = False`):** Heavier (`25.27 cm³` vs `22.98 cm³`, losing `~2,290 mm³` of elastic lightweighting; `enable_honeycomb = False` remains parametric).

### Visual contract (CAD tasks)
![Design preview — iso_ne](../../visual_contracts/2026-12-11-arrma-granite-wing-spacer_design_iso_ne.svg)

![Design preview — top](../../visual_contracts/2026-12-11-arrma-granite-wing-spacer_design_top.svg)

![Design preview — front](../../visual_contracts/2026-12-11-arrma-granite-wing-spacer_design_front.svg)

---

## DfAM-FDM Verification & Print Settings

All verification checks (`vibe/skills/dfam-fdm/SKILL.md`, process baseline `n = 0.4 mm`, `e = 0.45 mm`, `h = 0.20 mm`, `θ_max = 45°`, `L_bridge = 10.0 mm`) ran via `tmp/verify_wing_spacer_dfam.py` with positive controls first:

| Check | Positive Control | Spacer Result (`fdm_standard`) | Disposition |
|---|---|---|---|
| **C1** Overhang map | 60° wedge `200.00 mm²`; 30° wedge `0`; pier slab `99.00 mm²` | `0` non-horizontal overhangs `> 45°` (`30°` angled regular flat-top hex walls); `556.03 mm²` horizontal ceilings across `48` faces (`16` OH5(b) + `20` end-lobe hexes + `12` arm hexes) | **PASS** |
| **C2** Bridge spans | `counterbore_bridge="none"` annular `innerWires = 1`; `34°` cantilever `ok = False`; `34°` 2 mm bridge `1.90 mm` `ok = True` | Both `stepped` and `membrane` modes have `0` inner wires; end-lobe hex bridges `1.9 mm` (`90°` along `Y`); arm hex bridges `1.5 mm` (`±34.05°` along arm axis); OH5(b) `Z = 2.20` (`6.1 mm`), `Z = 2.40` (`3.4 mm`), `Z = 2.60` corners (`0.657 mm²`, `1.75 × 1.75 mm`, supported at `Z = 2.55`); `membrane` max `7.00 mm` (limit `10.0 mm`) | **PASS** |
| **C3** Min wall thickness | `0.3 mm` fin flagged `0.300 mm` (`wall`); 3-layer cup flagged `0.600 mm` (`floor`) | `0` hits below `max(3e, 4h) = 1.35 mm` (`hits = 0`) | **PASS** |
| **C3b** Small holes | `hole_finder.py` on STEP | All fastener bores `≥ 3.50 mm` (`> 3n = 1.20 mm`) | **PASS** |
| **C4** Layer grid | `Z = 1.1 mm` block flagged; `Z = 1.2 mm` clean | Planes at `[0.0, 2.2, 2.4, 2.6, 3.6, 4.8, 6.0, 6.8, 7.2, 8.4, 8.8, 9.2, 10.8, 11.2, 11.6, 12.8, 13.2, 14.0, 15.2, 15.5, 16.4, 20.0, 22.0] mm`; only `Z = 15.50 mm` (`4.5 mm` user-specified groove depth) is half-layer off `0.20 mm` grid; `center_groove_depth = 4.6` verified 100% on-grid | **PASS** (accepted M2/C4 user-depth deviation) |
| **C5** Floating islands | Hovering box at `Z = 0.1 mm` flagged `[0.1]` | `islands = []` | **PASS** |
| **C6** Kinematic fit | Overlapping boxes `> 0.0 mm³` | Stacked at `ΔZ = 20.0 mm`: seated interference `0.000000 mm³`; `+0.50 mm` X shift `9.811 mm³`; `+0.50 mm` Y shift `9.811 mm³` | **PASS** |

### Recommended TPU 72D Print Settings
- **Bed orientation**: Flat counterbore face (`Z = 0`) down on build plate; **0 supports**.
- **Layer height**: `0.20 mm` (matches `3.00 mm` honeycomb decks, all 32 flat-top hex ceilings/floors, and OH5(b) bridge steps).
- **Wall loops / perimeters**: **5–6 perimeters** (`≥ 2.25 mm` per side) so `1.60 mm` honeycomb walls, `2.60 mm` inner webs, `2.25 mm` groove walls, and `3.45 mm` counterbore walls fuse as **100% solid perimeters**.
- **Dry filament & retraction**: Dry TPU 72D (`55–65°C` prior to printing) and tune modest retraction (`~1–2 mm`) so the 32 regular flat-top hexagon cells stay crisp with minimal stringing.

---

## Data & Interface Contracts

- Module: [`vibe_cading/rc/arrma_granite_wing_spacer.py`](../../vibe_cading/rc/arrma_granite_wing_spacer.py)
- Class: `ArrmaGraniteWingSpacer` (exposes read-only `.solid` returning a single valid `cq.Workplane`)
- Constructor parameters:
  - `thickness: float = 20.0`, `hole_spacing: float = 40.0`, `width: float = 54.0`, `height: float = 33.0`, `end_corner_radius: float = 3.0`
  - `screw_size: Literal["M2", "M2.5", "M3", "M4", "M5"] = "M3"`
  - `boss_diameter: float = 7.0`, `boss_height: float = 2.0`, `arm_width: float = 4.5`
  - `center_spine_width: float = 7.0`, `center_spine_length: float = 22.0`, `center_groove_width: float = 2.5`, `center_groove_depth: float = 4.5`, `groove_chamfer: float = 0.3`
  - `arm_fillet: float = 2.0`, `window_fillet: float = 2.0`
  - `bed_chamfer: float = 0.4`, `top_chamfer: float = 0.4`, `boss_chamfer: float = 0.3`, `bore_chamfer: float = 0.2`, `layer_height: float = 0.2`
  - `enable_honeycomb: bool = True`, `honeycomb_deck: float = 3.0`, `honeycomb_wall: float = 1.6`, `honeycomb_web_thickness: float = 2.6`
  - `counterbore_bridge: Literal["stepped", "membrane", "none"] = "stepped"`, `profile: ToleranceProfile | str | None = None`
- Read-only derived properties: `tolerance`, `end_column_width`, `bore_diameter`, `counterbore_diameter`, `counterbore_depth`, `total_height_z`, `hole_centers`, `arm_angle_deg`, `groove_floor_z`, `solid`.

---

## Tests

| # | Test description | Expected assertion | File / location |
|---|---|---|---|
| 1 | Single valid solid & envelope | `len(solids) == 1`, `isValid()`, bbox `54.00 × 33.00 × 22.00 mm`, `12,000 < vol < 24,000 mm³` | [`tests/rc/test_arrma_granite_wing_spacer.py`](../../tests/rc/test_arrma_granite_wing_spacer.py) |
| 2 | Profile-driven tolerances | `fdm_standard`, `petg`, `cnc` B-rep cylinder probes match expected bore/cbore radii | [`tests/rc/test_arrma_granite_wing_spacer.py`](../../tests/rc/test_arrma_granite_wing_spacer.py) |
| 3 | `+Z` Y-groove B-rep probe & controls | Floor at `Z = 15.50 mm` measures `2.50 × 22.00 mm`; `3.5 × 6.0` & `depth = 0.0` controls verified | [`tests/rc/test_arrma_granite_wing_spacer.py`](../../tests/rc/test_arrma_granite_wing_spacer.py) |
| 4 | Honeycomb weight reduction & regular hex geometry | `enable_honeycomb=True` reduces volume by `> 2,000 mm³` vs `False`; `0` planar overhangs `> 45°`; `32` flat hex ceilings (`0` inner wires) & `128` walls at `30.0°` | [`tests/rc/test_arrma_granite_wing_spacer.py`](../../tests/rc/test_arrma_granite_wing_spacer.py) |
| 5 | OH5(b), C4 grid & C6 stacking | `0` inner wires (`stepped`/`membrane`), `none` control fails, `4.6 mm` override 100% on-grid, C6 seated `0` / shift `> 1 mm³` | [`tests/rc/test_arrma_granite_wing_spacer.py`](../../tests/rc/test_arrma_granite_wing_spacer.py) |
| 6 | Parameter overrides & invalid rejection | `M4`, `thickness=15.0`, `spine=33.0`, `groove=0.0`, `enable_honeycomb=False`, `membrane` pass; invalid honeycomb/spine/groove bounds raise `ValueError` | [`tests/rc/test_arrma_granite_wing_spacer.py`](../../tests/rc/test_arrma_granite_wing_spacer.py) |
