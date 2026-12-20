# Design: Dual-Architecture RC Wheel Generator (Basher 2-Piece & Pin-Free Modular Scale 3-Piece, 5-Lug & 6-Lug)
<!-- Filename: 2026-12-19-modular-rc-wheel_design.md (tracked in git under docs/design_plans/) -->

## Meta
- **Date**: 2026-12-19
- **Requirements ref**: Interactive design session (2026-12-19) — modular scale RC architecture (load-bearing core + direct M4 locknut hub + swappable faceplate with optional `center_hole`), follow-up 5-lug option (`"basher_5bolt"`), and post-3D-inspection refinement removing perimeter Core alignment-pin bulges while keeping the monolithic 2-piece basher wheel (`WheelRim` + `WheelHub`) alongside the 3-piece modular scale wheel (`WheelCore` + `WheelFaceplate` + `WheelHub`); extends [`2026-12-09-rc-wheel-generator_design.md`](2026-12-09-rc-wheel-generator_design.md).
- **Track**: Large Architectural / Multi-Part Assembly / Shared-Contract Change (Track 3)
- **Pre-code independent review**: Completed Round 1; Round 2 waived by user in favor of direct implementation, live 3D HTML inspection, and post-implementation independent review.

---

## Objective
Support **both** wheel architectures side-by-side in `vibe_cading/rc/wheels/` across **6-lug** (`"basher_6bolt"` 6× M3, `"slw"` 6× 4-40) and **5-lug** (`"basher_5bolt"` 5× M3) mounting standards:
1. **2-Piece Basher Wheel (`RcWheel` / `assembly.py`):** Monolithic 1-piece `WheelRim` (revolved barrel + `WheelFace` / `MonsterBeetleFace`) + replaceable `WheelHub` — maximum impact durability and 100% backwards-compatible with `main` (preserving all 6 existing `visual_contracts.toml` SVGs byte-identically).
2. **3-Piece Modular Scale Wheel (`ModularRcWheel` / `modular_assembly.py`):** Load-bearing pin-free `WheelCore` (completely flat front seating face at `Z = +spec.web_thickness`, zero alignment-pin bulges) + swappable decorative `WheelFaceplate` (`MeshFaceplate` or `MonsterBeetleFaceplate`, clean unbroken outer perimeter ring, toggleable `center_hole: bool = True`) + replaceable `WheelHub` — radial location via the Core's 360° inner barrel wall rabbet and axial/rotational retention via the `N` central hub bolts.

---

## Architecture / Approach

### Shared foundations
- **`specs.py` (kernel-free):** `WheelSpec`, all 6 `WHEEL_PRESETS`, `CORE_OUTER_RING_WIDTH = 4.20`, `DEFAULT_FACEPLATE_THICKNESS = 3.2`, `resolve_wheel_spec()`, and `validate_spec_with_hub()`.
- **`hub_interfaces.py` (kernel-free top-level):** Polymorphic `_build_n_lobe_prism(n_lobes, ...)`, exact 2D signed distance `_min_distance_point_to_hex()`, and three registered `HubInterface` implementations in `HUB_INTERFACES`:
  - **`Basher6BoltInterface` (`"basher_6bolt"`, default):** 6× M3 on `21.0 mm` BCD (`30°, 90°, ...`), 6-lobe clutch `2.80 mm` deep (`min_boss_radius = 15.15 mm`), coplanar 12 mm & 14 mm hexes (`2.01 mm` `fdm_standard` wall on 14 mm hex).
  - **`Basher5BoltInterface` (`"basher_5bolt"`):** 5× M3 on `22.0 mm` BCD (`18°, 90°, 162°, 234°, 306°` — Y-axis symmetric and optimal `6°` offset from all 6 axle hex corners), 5-lobe clutch `2.80 mm` deep (`valley_radius = 10.4`, `min_boss_radius = 15.65 mm`), coplanar 12 mm & 14 mm hexes (`1.58 mm` `fdm_standard` / `1.51 mm` `petg` wall on 14 mm hex).
  - **`SlwInterface` (`"slw"`):** Vanquish SLW compatible 6× 4-40 on `16.92 mm` BCD + `12.70 mm` hub-centric pilot (`12 mm` coplanar; `14 mm` automatically stepped).
- **`_barrel_shell.py` (shared CadQuery helper):** Revolved 2-step glue-bead shell (`build_barrel_shell()`), 45° rear gusset (`build_rear_gusset(..., max_radial_leg=...)`), and bounded radial vent holes (`cut_radial_vents()`), reused identically by `WheelRim` and `WheelCore` with zero duplication.
- **`hub.py` (`WheelHub`):** Single polymorphic replaceable axle hub serving both architectures with invariant `3.20 mm` M4 direct clamping floor (`nut_seat_z = hex_roof_z + 3.20 mm`), `wheel_offset` / `hub_height`, `14 mm` SLW stepped-hex guard, and `demo(**kwargs)` forwarding `profile`.

### 1. 2-Piece Basher Wheel (`WheelRim` + `WheelFace` + `WheelHub` → `RcWheel`)
- **`rim.py` (`WheelRim`):** Monolithic 1-piece printable rim fusing `build_barrel_shell()`, `build_rear_gusset(max_radial_leg=None)`, and `WheelFace.build_web_solid()`, then cutting the rear `HubInterface` pocket and optional `vented=True` drum vents.
- **`faces/protocol.py` (`WheelFace`):** Preserves `main`'s contract (`solid`, `spec`, `hub_interface`, `build_web_solid(outer_overlap=0.6, rear_gusset=None) -> Solid`).
- **`faces/monster_beetle.py` (`MonsterBeetleFace`):** Authentic dual-ring cutouts (`hole_count: int | None = None`, defaulting to `hub_interface.bolt_count`: 6+6 on 6-lug, 5+5 on 5-lug, 0 for solid dish), true Euclidean `min(hypot)` bolt-clearance checks across `bolt_positions()`, and open-bore `recess_bolts=True` radial wall guardrail (`>= 1.20 mm`). Byte-identical to `main` on default `2.2_mt` + `basher_6bolt` (`0` visual-contract drift).
- **`assembly.py` (`RcWheel`, `assemble`):** 2-body compound (`WheelRim` + `WheelHub`), `assemble()` returning `[("WheelRim", "gold"), ("WheelHub", "royalblue")]`.

### 2. 3-Piece Pin-Free Modular Scale Wheel (`WheelCore` + `WheelFaceplate` + `WheelHub` → `ModularRcWheel`)
- **`core.py` (`WheelCore`):** Load-bearing core with clean flat front seating face at `Z = +spec.web_thickness` (**zero alignment pins or bulges**), always-open center wrench bore (`Ø 12.2 mm` Basher5/6Bolt, `Ø 11.2 mm` SLW), rear `HubInterface` pocket, `N` through-bolt clearance bores, and two `web_style` modes:
  - `"spoked"` (default): `N` bolt-aligned radial spokes connecting `build_barrel_boss_ring()` to a continuous `4.20 mm` outer perimeter ring (`CORE_OUTER_RING_WIDTH`), with `N` filleted lightening windows (`r_fillet <= 1.50 mm`), rear gusset clamped to `<= CORE_OUTER_RING_WIDTH` (zero overhang into windows), and automatic circular-boss chord sagitta guard (`SLW`). Falls back to solid disc when radial span `< 3.50 mm` (e.g. `1.9_crawler` + Basher5/6Bolt).
  - `"solid"`: Unbroken full-thickness basher web disc with unclamped `rear_gusset_size`.
- **`faces/protocol.py` (`WheelFaceplate`):** Runtime-checkable contract (`solid`, `spec`, `hub_interface`, `faceplate_thickness`, `center_hole`).
- **`faces/_common.py`:** Shared `validate_faceplate_thickness()` (`>= 1.60 mm`, `web_thickness + faceplate_thickness <= front_projection`, `recess_bolts` clamping flange `>= 1.60 mm`), `validate_open_bore_recessed_bolts()` (`>= 1.20 mm` radial wall between counterbores and open center wrench bore), `build_closed_center_cap()` (support-free 45°-vaulted dome with `Ø 4.80 mm` apex, vertical axle-tip headroom `max_nut_seat_z + 7.30 - web_thickness` clearing a `5.0 mm` M4 flange locknut + `2.0 mm` stub-axle tip across all presets/profiles, 45° self-supporting lower flange taper when `z_flange > 0`, profile-derived `r_dome_outer`, and `>= 1.50 mm` dome-wall guardrail), `apply_center_feature()`, and `cut_faceplate_bolts()`.
- **`faces/mesh.py` (`MeshFaceplate`, registry key `"mesh"`):** Clean unbroken circular outer perimeter ring (`2.20 mm` wide, `0.60 mm` 45° front bevel, zero pin bosses), central hub ring (`head_margin = 0.60` default, `1.40` when `recess_bolts=True`), `spoke_groups` split Y-spokes (auto-matching `hub_interface.bolt_count`: 6→12 or 5→10 branches, `spoke_width >= 1.35 mm`), and `demo(**kwargs)` forwarding `profile`.
- **`faces/monster_beetle.py` (`MonsterBeetleFaceplate`, registry key `"monster_beetle"`):** Standalone flat-backed `Z = 0` dual-ring cutout faceplate (`hole_count: int | None = None`, auto-matching `N`), tip-filleted outer half-circles (guarded for `outer_dia > 2 * tol.free.radial + 0.2` and clamped to `0.4 * chord_gap`), and true Euclidean bolt-clearance checks.
- **`faces/__init__.py`:** PEP 562 lazy exports for both `WHEEL_FACES` (`resolve_wheel_face`) and `WHEEL_FACEPLATES` (`resolve_wheel_faceplate`, supporting `center_hole: bool | None = None`).
- **`modular_assembly.py` (`ModularRcWheel`, `assemble` — re-exported as `assemble_modular`):** 3-body compound (`WheelHub`, `WheelCore`, `WheelFaceplate`; 2-body when `faceplate=None`). `assemble()` orders pieces monotonically inboard `-Z` → outboard `+Z` (`WheelHub → WheelCore → WheelFaceplate`) so CLI `--explode Z=...` separates parts in accurate physical order.

### Coordinate system

| Component | Local Origin `(0, 0, 0)` | Axis Extent (`2.2_mt`, `Basher5/6Bolt`, `offset=0`) | Print Frame Transform | Assembly Placement |
|---|---|---|---|---|
| **Shared (`RcWheel` / `ModularRcWheel`)** | Rotation axis `(0, 0)` at Rim/Core–Hub mating plane `Z = 0` | `Z ∈ [-29.0, +19.0]` (Hub `zmin = -5.0`; Faceplate `zmax = +9.2` open / `+14.40` closed Basher / `+12.00` closed SLW) | — | — |
| **`WheelRim` / `WheelCore`** | Center of Rim/Core–Hub mating plane | Barrel `Z ∈ [-29.0, +19.0]`; web `Z ∈ [0, +6.0]` (flat top on `WheelCore`); rear gusset `Z ∈ [-4.2, 0]` (`spoked`) / `[-4.5, 0]` (`solid`) | Translate `(0, 0, -z_back)` (rear flange on bed, single flat support under `Z = 0` web) | `(0, 0, 0)` |
| **`WheelFaceplate`** | Center of flat back mating face | Flat plate `Z ∈ [0, +3.2]` (`center_hole=True`); closed dome `Z ∈ [0, +8.40]` (`Basher5/6Bolt`) / `[0, +6.00]` (`SLW`, `2.2_mt`) | **Native `Z = 0` on bed** (`+Z` up, 100% support-free) | `(0, 0, +spec.web_thickness)` (`+exploded` when exploded) |
| **`WheelHub`** | Center of Rim/Core–Hub mating shoulder | Body `Z ∈ [-5.0, 0]`; `N`-lobe clutch `Z ∈ [0, +2.8]`; raised nut boss `Z ∈ [+2.8, +3.9]` | Translate `(0, 0, +hub_thickness)` (rear hex back face on bed) | `(0, 0, 0)` (`-exploded` when exploded) |

### Visual contracts
All 6 byte-pinned HLR SVG contracts registered in [`visual_contracts.toml`](../../visual_contracts.toml) for `vibe_cading.rc.wheels.assembly.RcWheel` remain untouched from `main` and pass `check_visual_contract_freshness.py --backend cadquery` (`45 / 45` fresh, `0` drifted).

### Alternatives rejected
- **Perimeter alignment-pin bulges on `WheelCore` & inward pin bosses/sockets on `WheelFaceplate`:** Removed after the user inspected the live interactive 3D HTML models; unnecessary visual clutter and extra FDM fit features for a scale wheel already located radially by the barrel inner wall and keyed by `N` central bolts.
- **Replacing the 1-piece basher `WheelRim` entirely:** Rejected after user review — bashers benefit from the monolithic `WheelRim + WheelHub` strength, while modular scale RC builds benefit from `WheelCore + WheelFaceplate + WheelHub`.
- **Perimeter M2 cosmetic screws / heat-set inserts:** Deferred by user (central `N`-bolt sandwich only).
- **Reusing `21.0 mm` BCD for `Basher5BoltInterface`:** Rejected because `gcd(5, 6) = 1` puts bolts within `6°` of 14 mm hex corners; `22.0 mm` BCD raises exact minimum wall to `1.58 mm` (`fdm_standard`) / `1.51 mm` (`petg`).

---

## Dimension Table (`2.2_mt`, `fdm_standard` unless noted)

| Dimension | Nominal Value | Printed (`fdm_standard`) | Source / Rationale |
|---|---|---|---|
| Outer / inner bead seat Ø (`2.2_mt`) | `55.88 mm` | `55.88 mm` | Existing ROAR 2.2 preset |
| Barrel width / front projection / `z_back` / `z_mid` | `48.0 / +19.0 / -29.0 / -5.0 mm` | `48.0 mm` | Deep-dish preset (`13.0 mm` dish above web) |
| Barrel wall / inner bore radius (`r_in`) | `3.00 mm` / `24.20 mm` | `r_in = 24.20 mm` | 4S basher stiffness (`> 6 × e`) |
| `Basher6BoltInterface` | 6× M3 on `21.0 mm` BCD (`30°, 90°, ...`), 6-lobe clutch `2.80 mm` D | 14 mm hex wall `2.01 mm` (`fdm`) / `1.94 mm` (`petg`) | Existing proven 6-lug basher standard |
| `Basher5BoltInterface` | 5× M3 on `22.0 mm` BCD (`18°, 90°, 162°, 234°, 306°`), 5-lobe clutch `2.80 mm` D | 14 mm hex wall `1.58 mm` (`fdm`) / `1.51 mm` (`petg`) | Optimal `6°` hex-corner offset, exact 3D `BRepExtrema`-verified |
| Core web thickness / outer perimeter ring | `6.00 mm` / `4.20 mm` (`R ∈ [20.00, 24.20]`) | `6.00 mm` / `4.20 mm` | Clean flat seating face; clamps `"spoked"` rear gusset |
| Core spoked web (`N = 5` or `6`, bolt-aligned) | Width `round(32.4 / N, 2)` (`5.40 mm` 6-spoke, `6.48 mm` 5-spoke) × `6.00 mm` | `5.40 / 6.48 × 6.00 mm` | Zero-eccentricity torque transfer; `r_fillet <= 1.50 mm` |
| Open center wrench bore (`Basher5/6Bolt` / `SLW`) | `Ø 12.20 mm` / `Ø 11.20 mm` | `Ø 12.50 mm` / `Ø 11.50 mm` | Direct M4 locknut & 7 mm nut-driver access |
| Faceplate thickness / outer radius | `3.20 mm` / `r_in` (`24.20 mm`) | `3.20 mm` / `r_in - free.radial` (`24.05 mm` `fdm`, `24.00 mm` `petg`) | 16 layers at 0.2 mm; fits `1.9_crawler` dish |
| Closed cap (`center_hole=False`, `Basher5/6Bolt`) | Cyl `R = 5.40`, 45° cone to `R = 2.40`, roof `1.60` → `z_top = 8.40 mm` (`2.2_mt`), `R_outer = 7.00` | Wall `1.60 mm`, apex `Ø 4.80 mm` | Clears `Ø 10 × 5.0 mm` M4 flange locknut + `2.0 mm` axle tip |
| Closed cap (`center_hole=False`, `SLW`) | Cyl `R = 4.35` (45°-tapered `R = 5.15` flange step if `web < 4.50`), 45° cone + vertical tip pocket to `max_nut_seat_z + 7.30 - web_thickness` → `z_top = 6.00 mm` (`2.2_mt`), `6.80 mm` (`1.9_crawler`) | Wall `>= 1.51 mm` (`1.9_crawler`, `petg`), apex `Ø 4.80 mm` | Clears M4 hex + `2.0 mm` axle tip at worst-case `max_nut_seat_z = +3.10 mm` |
| `MeshFaceplate` outer ring & Y-spokes | Ring `2.20 mm`, `0.60 mm` chamfer, `spoke_groups = None` (auto `N`), `spoke_width = 2.00 mm`, hub margin `0.60 mm` (`1.40 mm` if `recess_bolts=True`) | `2.00 mm` spokes, `>= 1.40 mm` counterbore wall | Clean unbroken circular outer ring; zero pin bosses |
| `MonsterBeetleFace` / `MonsterBeetleFaceplate` | `hole_count = None` (auto `N`: 6+6 or 5+5), outer `Ø 10.60 mm` / inner `Ø 6.40 mm` (`2.2_mt`) | Tip fillet clamped to `min(1.2, 0.15*d, 0.4*chord_gap)` on Faceplate | Authentic Monster Beetle look; safe at tiny `outer_dia` & `hole_count=12` |

---

## Special Considerations
- **DfAM-FDM:** All `WheelFaceplate` variants print flat on `Z = 0`, 100% support-free (`non_bridge_area_mm2 == 0.0`, `failed_count == 0`, `islands_z == []`). `WheelCore` / `WheelRim` and `WheelHub` inherit their accepted P1 flat-under-web / hex-roof single support blocks.
- **Structural Integrity:** 100% of drive torque passes through the `N`-lobe clutch (never the bolts or decorative faceplate) and 100% of axle clamping passes directly through `WheelHub`'s `3.20 mm` clamping floor. For heavy basher impact loads, `WheelRim` (`RcWheel`) is recommended; `ModularRcWheel` targets scale RC builds (accepted `ST12` deviation: central bolt preload passes through the solid `3.2 mm` decorative faceplate hub ring; print in PETG/PLA+ with `>= 4` wall loops or use M3 washers).
- **Accepted inherited deviations:** `SlwInterface` `0.36 mm` (`0.21 mm` `petg`) pilot-to-bolt wall (inherent to Vanquish `0.500"` / `0.666"` standard) and `2.2_3.0_sct` `57.4°` rear gusset (carried over from `main`).

---

## Implementation Status (All Complete)
- [x] **T1 — Shared spec, barrel shell & 5-lug hub interface:** `specs.py` (pin-free), `_barrel_shell.py`, `hub_interfaces.py` (`Basher5BoltInterface`, `_build_n_lobe_prism`, `_min_distance_point_to_hex`).
- [x] **T2 — Dual wheel bodies:** `rim.py` (restored `WheelRim` for bashers) & `core.py` (pin-free flat `WheelCore` for modular scale).
- [x] **T3 — Dual face protocols & shipped styles:** `faces/protocol.py` (`WheelFace` & `WheelFaceplate`), `faces/_common.py`, `faces/mesh.py` (unbroken outer ring `MeshFaceplate`), `faces/monster_beetle.py` (`MonsterBeetleFace` & tip-fillet-guarded `MonsterBeetleFaceplate`), `faces/__init__.py` (both lazy registries).
- [x] **T4 — Assemblies, Hub & exports:** `assembly.py` (`RcWheel` 2-piece basher), `modular_assembly.py` (`ModularRcWheel` 3-piece scale, Z-monotonic `assemble`), `hub.py` (`demo(**kwargs)` forwarding `profile`), `__init__.py`.
- [x] **T5 — Contracts & tests:** Restored `main`'s `visual_contracts.toml`, 6 `RcWheel` SVGs, `tests/tools/test_render_png.py`, and `tests/mcp/test_tools.py` untouched; updated `tests/test_protocols.py` (`WheelFace` + `WheelFaceplate` + 3 hub interfaces), `tests/tools/test_engine_api_allowed_values.py` (8-class `_GROUP_F` + 2-class `_GROUP_H` = `50` emitted sites), and `tests/test_rc_wheels.py` (both architectures + regressions for tiny `outer_hole_diameter` and `hole_count=12`).
- [x] **T6 — Verification, visuals & live 3D previews:** Regenerated `vibe_cading/engine_api.json` (schema 1.3, `99` classes), bumped `pyproject.toml` to `0.7.2`, passed `45/45` CadQuery visual contracts, `flake8`, backend/MCP isolation, dead-code, SPDX headers, doc links, `dfam_check.py`, targeted `pytest` (`442 passed`), shaded PNG sheets, and 6 compact `< 1.3 MB` interactive 3D HTML previews (`http://192.168.1.184:8765/`).

---

## Sign-Off

### Pre-Implementation Gates
- [x] **Pre-code Independent Reviewer** — Round 1 `BLOCK` (4 findings resolved); Round 2 waived by user in favor of direct implementation & post-implementation review.
- [x] **Human Design Gate** — Aligned in chat + updated after live 3D HTML inspection (removed Core pins/bulges; retained 2-piece basher `WheelRim` alongside 3-piece modular scale `WheelCore`).

### Implementation & Verification
- [x] All implementation tasks completed (`[x]`)
- [x] Shaded PNG contact sheets + live interactive 3D HTML previews visually verified
- [x] Automated validation green (`engine_api.json` schema 1.3 / 99 classes, 45/45 CadQuery visual contracts fresh, `dfam_check.py` PASS, `flake8` / isolation / dead code / headers / doc links PASS, `pytest` green)

### Post-Implementation / PR Review
- [x] **Independent Reviewer** (fresh-context diff review via `vibe/agents/reviewer.md`) — Dual-architecture Round 2: **`APPROVE WITH COMMENTS`** (0 blocking findings, 7 non-blocking notes).
- [ ] **Merged** — PR ready for CI & squash-merge.

---

## Independent Review Log
- **Pre-code Review Round 1 (superseded pin-based 3-piece brief):** `BLOCK` — 4 findings resolved before implementation.
- **Post-implementation Review Rounds 1–3 (superseded pin-based 3-piece-only revision):** Rounds 1 & 2 caught real edge cases (`MeshFaceplate` recessed counterbore wall, `MonsterBeetleFaceplate` mismatched `hole_count`, SLW thin-web 45° flange taper, SLW `2.0 mm` axle-tip headroom, SLW open-bore recessed-bolt guardrail) — all fixed and preserved in current code; Round 3 issued `APPROVE WITH COMMENTS` on that superseded revision.
- **Post-implementation Review — Dual-Architecture Round 1 (2026-12-19):** `BLOCK` — 2 findings: (1) `MonsterBeetleFaceplate` tip-fillet crashed on `outer_hole_diameter <= 2*tol.free.radial` (seam edge) and `hole_count=12` (chord-gap overflow); (2) this design doc still described the superseded pin-based 3-piece-only revision. Both resolved in code, regression tests, and this document.
- **Post-implementation Review — Dual-Architecture Round 2 (2026-12-19):** `APPROVE WITH COMMENTS` — 0 blocking findings; 7 non-blocking notes (`SLW` closed-cap PETG radial locknut corner clearance `-0.041 mm` due to physical `16.92 mm` BCD constraint, `hole_count >= 16` tripping `solid_count` assertion instead of `ValueError`, duplicated dual-ring logic & missing `MonsterBeetleFaceplate.demo()`, duck-typed `HubInterface` attrs, stale `hub.py:198` comment, minor doc wording/count nits, and `0.7.2` patch-bump note). All CI/static gates, `45/45` visual contracts, targeted pytest (`365 passed, 1 xfailed` by reviewer; `430 passed, 3 skipped, 1 xfailed` full targeted suite), shaded PNG renders, section slices, and adversarial DfAM/B-Rep sweeps passed.
