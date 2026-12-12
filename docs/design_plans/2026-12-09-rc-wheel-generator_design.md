# Design: Parametric RC Wheel Generator (3-Piece Sandwich Architecture)
<!-- Filename: 2026-12-09-rc-wheel-generator_design.md (tracked in git under docs/design_plans/) -->

## Meta
- **Requirements ref**: Interactive design session (2026-12-09) + [`tmp/rc_wheel_research.md`](../../tmp/rc_wheel_research.md)
- **Requester role**: User (Human PM / Maintainer)
- **Date**: 2026-12-09
- **Dialog rounds**: 2

---

## Objective
Design a generalized, parametric RC wheel generator in `vibe_cading` using a **3-piece bolt-clamped sandwich architecture** (interchangeable outer Face + tire Barrel + replaceable Hub clamped by a single 6-bolt circle), shipping first with a **2.2" Monster Truck wheel** featuring a **Tamiya Monster Beetle–inspired deep-dish face** and supporting both an **open basher-grade metric 6-bolt hub interface (`Basher6Bolt`)** and the **Vanquish SLW standard (`SLW`)** across 12 mm and 14 mm hex drives.

---

## Architecture / Approach

### Approach chosen

The wheel decomposes into **three physically distinct, independently buildable and printable components** clamped together by **one shared set of 6 front-entry bolts**, plus two composable interface protocols (`HubInterface` and `WheelFace`) and a preset registry (`WheelSpec`) for rim-size / vehicle-category generalization:

```text
  OUTBOARD (+Z, show face)         MID (tire barrel)              INBOARD (-Z, axle side)
┌─────────────────────────┐    ┌──────────────────────────┐    ┌──────────────────────────┐
│  WheelFace              │    │  WheelBarrel             │    │  WheelHub                │
│  (e.g. MonsterBeetleFace│───►│  • 2-step glue beads     │◄───│  • 12mm / 14mm hex drive │
│   deep dish, 6+6 holes, │    │  • outer rabbet step     │    │  • configurable offset   │
│   raised 6-bolt boss)   │    │  • spoked or solid web   │    │  • 6-lobe torque boss or │
│                         │    │  • rear torque pocket    │    │    SLW 0.500" pilot      │
└─────────────────────────┘    └──────────────────────────┘    └──────────────────────────┘
            │                               │                                ▲
            └──── 6× front-entry bolts pass through Face & Barrel web ───────┘
                  direct self-tapping into printed Hub (or threaded CNC SLW hub)
```

1. **Generalization via `WheelSpec` presets + physical overrides**
   - Rim geometry is parameterized by independent `outer_bead_dia` and `inner_bead_dia` (supporting both standard single-diameter sizes `1.55"`, `1.9"`, `2.2"`, `2.8"`, `3.8"` and stepped Short Course `2.2"/3.0"`), `width`, `flange_height`, `flange_thickness`, `bead_groove_depth`, `bead_groove_width`, `bead_seat_width`, `barrel_wall`, `front_projection`, and `vent_holes`.
   - Named category presets (`"2.2_mt"` default, `"2.2_buggy_rear"`, `"2.2_crawler"`, `"1.9_crawler"`, `"2.8_mt"`, `"2.2_3.0_sct"`) populate sensible starting dimensions while remaining individually overridable via constructor arguments (including caliper-measured glue bead overrides for tires such as the JConcepts Renegades Jr. 2.2").

2. **Pluggable `HubInterface` protocol — dual standard support**
   - **`Basher6BoltInterface` (default — open metric basher standard):**
     - **6× M3** on **22.0 mm BCD** (`R = 11.0 mm`), clocked at `30°, 90°, 150°, 210°, 270°, 330°`.
     - **Positive torque interlock:** A **3.0 mm deep 6-lobe scalloped pocket** on the rear of the Barrel mates with a matching raised 6-lobe boss on the Hub (peaks at `R = 14.8 mm` wrapping each M3 screw; valleys at `R = 10.5 mm` at `0°, 60°, ...`). The 6-lobe clutch carries **100% of rotational basher torque** and provides hub-centric radial centering; the 6 M3 bolts act in axial clamping tension only.
     - **Coplanar 12 mm & 14 mm hex support:** Axle hex vertices sit at `0°, 60°, ...` (CadQuery `polygon(6, ...)` default) so hex **flats** face the 6 bolts at `30°, 90°, ...`. Even on a **14 mm hex** (`fdm_standard` flat `R = 7.15 mm`, corner `R = 8.26 mm`), minimum wall thickness is **2.51 mm** to the M3 direct-tap pilot hole (`R = 1.34 mm`) and **2.24 mm** from hex corner to lobe valley (`R = 10.5 mm`).
     - **Direct self-tapping in printed Hub (default):** M3 pilot bore = `2.60 mm` nominal + `profile.press.radial` (`2.68 mm` printed on `fdm_standard`, `2.72 mm` on `petg`, `2.60 mm` on `cnc`).
     - **Nut-driver access:** Ø `13.0 mm` nominal (`13.30 mm` printed) center bore through Face and Barrel clears a standard 7 mm nut driver + M4 flanged wheel locknut.
   - **`SlwInterface` (Vanquish SLW compatible):**
     - **6× 4-40** on **16.92 mm (0.666") BCD** (`R = 8.46 mm`) + **12.70 mm (0.500")** hub-centric center pilot (`2.0 mm` tall).
     - Bolts directly to off-the-shelf CNC aluminum SLW hubs (225–850 offsets) or 3D-printed SLW hubs.
     - **14 mm hex clash guard:** Because a 14 mm hex corner (`R = 8.26 mm`) intersects the 16.92 mm SLW bolt circle (`R = 8.46 mm`), printable SLW hubs automatically step the hex pocket axially behind the bolt engagement depth whenever `hex_corner_r + min_wall > bcd/2 - tap_r` (with a minimum offset check raising `ValueError` if hub thickness is insufficient).

3. **Three independently buildable solid classes**
   - **`WheelBarrel`:** Revolved 2-step glue-bead outer shell, outer front locating rabbet (`R = 25.4 mm`, `4.5 mm` deep) that supports the interchangeable Face around its full perimeter, 2 radial air vent holes (`Ø 2.5 mm`) at barrel mid-plane, rear hub torque pocket, and a `6.0 mm` thick recessed structural web (`web_style="spoked"` default: 12 triangulated Y-ribs routed along `15°/45°/...` that stay 100% hidden behind solid face lands so **both** staggered rings of 6 Monster Beetle holes are unobstructed see-through; or `web_style="solid"` for universal closed backing behind arbitrary spoke counts).
   - **`MonsterBeetleFace` (implementing `WheelFace` protocol):** Deep-dish revolved face with raised central 6-bolt counterbored hub ring (`R = 14.4 mm`, `5.2 mm` thick, M3 SHCS counterbored flush), inner flat/lightly dished disc with **6 circular cutouts** (`R_pitch = 17.6 mm`, `Ø 5.4 mm` at `0°, 60°, ...`), steep sloped dish transition with **6 staggered circular cutouts** (`R_pitch = 21.1 mm`, `Ø 5.4 mm` at `30°, 90°, ...`), and a stepped outer lip seating concentrically into the Barrel's front rabbet (`0.5 mm` inset behind outer bead flange for curb protection).
   - **`WheelHub`:** Parametric replaceable hub accepting `hex_size` (`12.0` or `14.0` mm, or custom), `offset` (intuitive sign: `0.0` aligns axle hex floor with wheel mid-plane `Z_mid = -4.0 mm`; **positive `offset`** widens track by thickening hub in `-Z`), `hex_depth` (`6.0 mm`), and `hub_interface` (`"basher_6bolt"` or `"slw"`).
   - **`RcWheelAssembly` (module-level `assemble()`):** Composes `WheelBarrel`, `WheelFace`, and `WheelHub` at their exact mating datums for `view.py --assembly` and exploded inspection.

### Coordinate system

Grounded in existing `vibe_cading/rc/` conventions (`FreespinHexHub` and `HexHubWithBearing`: rotation axis = `Z`, `-Z` = knuckle/inboard side, `+Z` = wheel/outboard side) and visually verified against the attached reference photograph and prototype SVGs:

| Component | Local Origin `(0, 0, 0)` | Axis Convention | Assembly Placement |
|---|---|---|---|
| **Shared Assembly** | Wheel rotation axis at `(X=0, Y=0)`; `Z = 0` at Barrel–Hub mating plane | `+Z` = outboard (show face); `-Z` = inboard (knuckle/axle side) | — |
| **`WheelBarrel`** | Center of Barrel–Hub mating plane (bottom of structural web) | Web `Z ∈ [0, +6.0]`; front lip `Z = +20.0`; rear lip `Z = -28.0` (`width = 48.0 mm`, mid-plane `Z_mid = -4.0`) | `(0, 0, 0)` |
| **`MonsterBeetleFace`** | Center of Face–Barrel mating plane (bottom of central hub boss) | Boss `Z ∈ [0, +5.2]`; outer rim lip top `Z = +13.5` (print bed sits flat at `Z = 0`) | `(0, 0, +web_thickness)` = `(0, 0, +6.0)` |
| **`WheelHub`** | Center of Barrel–Hub mating shoulder | Hub body `Z ∈ [-hub_thickness, 0]`; torque boss / pilot `Z ∈ [0, +interlock_depth]` | `(0, 0, 0)` |

*Orientation note for `preview.py` visual contracts:* In CadQuery's SVG exporter (`vibe_cading/tools/preview.py`), `iso_bot_ne = (1, -1, +1)` and `bottom = (0, 0, +1)` place the camera on the **`+Z` (outboard show-face)** side, while `iso_ne = (1, -1, -1)` and `top = (0, 0, -1)` place the camera on the **`-Z` (inboard hub)** side. Both sides are included below so reviewers verify both the Monster Beetle show face and the 6-lobe replaceable hub.

### Visual contract (CAD tasks)

**Show-face isometric (`iso_bot_ne`, outboard `+Z`) and rear hub-side isometric (`iso_ne`, inboard `-Z`):**

![Design preview — show face iso_bot_ne](../../visual_contracts/2026-12-09-rc-wheel-generator_design_iso_bot_ne.svg)
![Design preview — hub side iso_ne](../../visual_contracts/2026-12-09-rc-wheel-generator_design_iso_ne.svg)

**Orthographic plan views (`bottom` = show face, `top` = rear hub) and profile (`front`):**

![Design preview — show face plan](../../visual_contracts/2026-12-09-rc-wheel-generator_design_bottom.svg)
![Design preview — rear hub plan](../../visual_contracts/2026-12-09-rc-wheel-generator_design_top.svg)
![Design preview — front elevation](../../visual_contracts/2026-12-09-rc-wheel-generator_design_front.svg)

**Exploded 3-piece sandwich view (`Face` + `Barrel` + `Hub`):**

![Design preview — exploded sandwich](../../visual_contracts/2026-12-09-rc-wheel-generator_design_exploded_iso_bot_ne.svg)

### Alternatives rejected
- **Pro-Line 6×30 hub interface:** Rejected because a 30 mm BCD + boss wall (~37 mm OD) physically clashes with the inner ring of 6 cutouts (`R = 14.9..20.3 mm`) on a 2.2" Monster Beetle wheel.
- **SLW-only hub interface:** Rejected because a 14 mm hex (`R_corner = 8.26 mm`) clashes radially with the 16.92 mm SLW bolt circle (`R = 8.46 mm`), forcing an axial offset penalty and relying on small 4-40 screw shear under 3S+ basher torque. Retained as an optional `HubInterface` implementation for 12 mm / crawler / CNC-hub compatibility.
- **Monolithic 1-piece printed rim (Face fused to Barrel):** Rejected because the sandwich stack lets a single set of 6 bolts clamp both Face and Hub, allows swapping face styles or printing the face in a contrasting color (e.g. silk gold) without ungluing the tire, and eliminates deep-dish printing overhangs on the face.
- **Captive M3 nuts / heat-set inserts as default:** User selected direct self-tapping M3 into plastic for minimum hardware (only 6× M3 SHCS per wheel); nut/insert retention can be added as an optional future hub parameter without breaking the interface.

---

## Dimension Table

| Feature | Nominal Value | Printed (`fdm_standard`) | Source / Rationale |
|---|---|---|---|
| Outer / inner bead seat Ø (`2.2_mt`) | `55.88 mm` (`2.200"`) | `55.88 mm` | ROAR 2.2 standard (`±0.30 mm`); caliper-overridable |
| Flange height (radial) | `2.80 mm` (OD `61.48 mm`) | `61.48 mm` | ROAR max `61.47 mm` / Tamiya `~62 mm` |
| Flange thickness (axial) | `2.00 mm` | `2.00 mm` | Basher FDM impact durability |
| Glue bead groove (2-step) | `2.50 mm` W × `1.00 mm` D | `Ø 53.88 mm` | JConcepts 2-step glue bead style; caliper-overridable |
| Bead seat shelf width | `3.50 mm` | `Ø 55.88 mm` | Tire bead seat contact |
| Center drum step-down | `0.74 mm` (drum `Ø 54.40 mm`) | `Ø 54.40 mm` | Positive bead retention + foam seating |
| Barrel overall width (`2.2_mt`) | `48.00 mm` | `48.00 mm` | Matches ~2.5" (`63.5 mm`) 2.2" MT tires (Renegades Jr.) |
| Barrel wall thickness | `3.00 mm` (`ID = 48.40 mm`) | `3.00 mm` | Basher stiffness (vs 1.4 mm hobby crawler walls) |
| Front rabbet locating step | `R = 25.40 mm`, depth `4.50 mm` | Face OD `50.50 mm` (`free.radial`) | Perimeter support for clamped Face |
| Barrel structural web thickness | `6.00 mm` (`Z = 0..6.0`) | `6.00 mm` | Leaves `3.0 mm` structural roof above `3.0 mm` torque pocket |
| Barrel front projection (`Z_front`) | `+20.00 mm` (`Z_back = -28.00`) | — | Deep-dish profile (`14.0 mm` dish); `Z_mid = -4.0 mm` |
| Radial air vent holes | `2 × Ø 2.50 mm` at `Z = -4.0` | `Ø 2.50 mm` | Standard RC tire venting (configurable `0..N`) |
| `Basher6Bolt` BCD | `22.00 mm` (`R = 11.00 mm`), 6× | `22.00 mm` | Fits 14 mm hex coplanar AND clears Monster Beetle holes |
| `Basher6Bolt` 6-lobe boss | Peaks `R = 14.80`, valleys `R = 10.50`, H `3.00` | Pocket `+slip.radial` (`0.05`), `+slip.axial` (`0.20`) | Zero-shear torque clutch; `≥2.24 mm` wall around 14 mm hex |
| `Basher6Bolt` bolts (M3 SHCS) | Clearance `3.20`, head `5.50 × 3.00`, tap `2.60` | Clr `3.50` (`free`), tap `2.68` (`press`) | ISO 4762 M3×16/18 SHCS direct-tap into Hub |
| Center nut-driver bore | `Ø 13.00 mm` | `Ø 13.30 mm` (`free`) | Clears 7 mm nut driver (`~11.5 mm` OD) & M4 flange nut |
| `SlwInterface` BCD & pilot | `16.92 mm` (`0.666"`), pilot `12.70 mm` (`0.500"`) × `2.00` | Pilot pocket `+slip.radial` (`12.80`) | Vanquish SLW standard (6× 4-40 SHCS) |
| Monster Beetle inner 6 holes | Pitch `R = 17.60 mm`, `Ø 5.40 mm` (`0°, 60°, ...`) | `Ø 5.40 mm` | Clears boss (`R=14.4`) by `0.5 mm`, barrel lobes by `1.47 mm` |
| Monster Beetle outer 6 holes | Pitch `R = 21.10 mm`, `Ø 5.40 mm` (`30°, 90°, ...`) | `Ø 5.40 mm` | Staggered 30° on sloped dish cone; clears inner wall (`R=24.2`) |
| Axle hex socket | `12.0` or `14.0 mm` AF × `6.0 mm` deep | `+2×free.radial` (`12.30` / `14.30` AF), `+free.axial` | Standard 1/10 RC hexes; flats clocked to 6 bolts |
| Axle through-bore (in Hub) | `Ø 5.20 mm` | `Ø 5.50 mm` (`free`) | Clears standard 5 mm RC stub axle |

---

## Data & Interface Contracts

Package location: `vibe_cading/rc/wheels/`

### Presets (`specs.py`)
- **`WheelSpec` (frozen dataclass — no public `@property` methods without `.solid` to stay clean for `engine_api`):**
  - `outer_bead_diameter: float = 55.88`
  - `inner_bead_diameter: float | None = None` (defaults to `outer_bead_diameter`; set `76.20` for 2.2/3.0 SCT)
  - `width: float = 48.0`
  - `flange_height: float = 2.8`
  - `flange_thickness: float = 2.0`
  - `bead_groove_depth: float = 1.0`
  - `bead_groove_width: float = 2.5`
  - `bead_seat_width: float = 3.5`
  - `drum_step_depth: float = 0.74`
  - `barrel_wall_thickness: float = 3.0`
  - `web_thickness: float = 6.0`
  - `front_projection: float = 20.0`
  - `rabbet_depth: float = 4.5`
  - `rabbet_step_width: float = 1.2`
  - `vent_holes: int = 2`
  - `vent_hole_diameter: float = 2.5`
  - Methods (not `@property`): `resolved_inner_bead_diameter() -> float`, `outer_inner_radius() -> float`, `rabbet_radius() -> float`, `z_back() -> float`, `z_mid() -> float`.
  - Invariants validated in `__post_init__`: `width > 2*(flange_thickness + bead_groove_width + bead_seat_width)`, `front_projection > web_thickness + rabbet_depth`, positive wall/flange dimensions.
  - Cross-contract validation: `validate_spec_with_hub(spec: WheelSpec, hub_interface: HubInterface) -> None` checks `spec.outer_inner_radius() > hub_interface.min_boss_radius` (called by `WheelBarrel`, `MonsterBeetleFace`, `WheelHub`).
- **`WHEEL_PRESETS: dict[str, WheelSpec]`** + `PresetName = Literal["2.2_mt", "2.2_buggy_rear", "2.2_crawler", "1.9_crawler", "2.8_mt", "2.2_3.0_sct"]` + `resolve_wheel_spec(preset="2.2_mt", spec=None, overrides=None) -> WheelSpec` (raises `ValueError` if both `spec` and non-default `preset` are provided; raises `TypeError` on unknown override keys).

### Hub Interface Protocol (`hub_interfaces.py`)
- **`@runtime_checkable class HubInterface(Protocol)`** (all profile args default `profile: ToleranceProfile | str | None = None`, normalized via `_resolve_profile()`):
  - `name: str`, `bolt_count: int`, `bolt_circle_diameter: float`, `bolt_angle_offset_deg: float`, `interlock_depth: float`, `center_bore_diameter: float`, `min_boss_radius: float`
  - `bolt_positions() -> list[tuple[float, float]]`
  - `bolt_clearance_diameter(profile=None) -> float`
  - `bolt_head_dims(profile=None) -> tuple[float, float]` (`diameter`, `depth`)
  - `bolt_tap_diameter(profile=None) -> float`
  - `build_hub_body(thickness: float) -> cq.Workplane` (`Z ∈ [-thickness, 0]`)
  - `build_hub_interlock(overlap: float = 0.5) -> cq.Workplane` (`Z ∈ [-overlap, +interlock_depth]`)
  - `build_barrel_pocket_cutter(profile=None) -> cq.Workplane` (includes `+slip.radial` and `+slip.axial` on both `Basher6Bolt` and `SLW` pilot + entry overcut)
  - `build_barrel_boss_ring(web_thickness: float, profile=None) -> cq.Workplane` (wall clearance tracks `profile.slip.radial`)
  - `check_hex_clearance(hex_across_flats: float, profile=None) -> tuple[bool, float]` (`(fits_coplanar, min_wall_mm)`)
- Bolt through-holes and Face counterbores reuse `vibe_cading.mechanical.holes.ClearanceHole` / `CounterboreHole` via a shared bolt-circle helper.
- Concrete implementations: **`Basher6BoltInterface`** (`"basher_6bolt"`) and **`SlwInterface`** (`"slw"`), plus `resolve_hub_interface(spec: str | HubInterface) -> HubInterface`.

### Component Classes
1. **`WheelBarrel`** (`barrel.py`):
   - `__init__(preset: PresetName = "2.2_mt", hub_interface: str | HubInterface = "basher_6bolt", web_style: Literal["spoked", "solid"] = "spoked", spec: WheelSpec | None = None, profile: ToleranceProfile | str | None = None, **spec_overrides)`
   - `.solid -> cq.Workplane` (single contiguous solid; `Z = 0` at Barrel–Hub mating plane).
2. **`@runtime_checkable class WheelFace(Protocol)`** & **`MonsterBeetleFace`** (`faces/protocol.py`, `faces/monster_beetle.py`):
   - `WheelFace` exposes `@property solid -> cq.Workplane`, `@property spec -> WheelSpec`, `@property hub_interface -> HubInterface`.
   - `WHEEL_FACES` registry + `resolve_wheel_face(face, spec, hub_interface, profile)`.
   - `MonsterBeetleFace.__init__(preset: PresetName = "2.2_mt", hub_interface: str | HubInterface = "basher_6bolt", inner_hole_count: int = 6, inner_hole_diameter: float | None = None, outer_hole_diameter: float | None = None, spec: WheelSpec | None = None, profile: ToleranceProfile | str | None = None, **spec_overrides)`
   - `.solid -> cq.Workplane` (single contiguous solid; `Z = 0` at Face–Barrel mating plane; outer rim lip bottom explicitly anchored at local `Z = (front_projection - web_thickness - rabbet_depth) + profile.free.axial` so the Face clamps flat at `Z = 0` without axial over-constraint; hole pitch radii and diameters scale cleanly with `outer_bead_diameter`).
3. **`WheelHub`** (`hub.py`):
   - `__init__(hex_across_flats: float = 14.0, wheel_offset: float = 0.0, hex_depth: float = 6.0, hub_interface: str | HubInterface = "basher_6bolt", preset: PresetName = "2.2_mt", axle_bore_diameter: float = 5.2, spec: WheelSpec | None = None, profile: ToleranceProfile | str | None = None, **spec_overrides)`
   - Derives `z_mid = spec.z_mid()`, nominal `hex_floor_z = z_mid - wheel_offset`, `hub_thickness = -hex_floor_z + hex_depth`; validates both axle-nut floor (`-hex_floor_z + interlock_depth >= 4.0 mm` and `-hex_floor_z >= 1.5 mm`) and minimum bolt thread engagement (`hub_thickness >= 6.0 mm`), raising `ValueError` otherwise. On `SlwInterface` when `check_hex_clearance` reports `fits_coplanar=False`, automatically steps the hex pocket axially behind the bolt engagement depth (requiring sufficient `wheel_offset` / `hub_thickness`).
   - `.solid -> cq.Workplane` (single contiguous solid; `Z = 0` at Barrel–Hub mating shoulder).
   - `@classmethod def demo(cls, **kwargs)` showing `12 mm` vs `14 mm` `Basher6Bolt` + `12 mm` `SLW` hubs side-by-side.
4. **`assembly.py`**:
   - `assemble(preset="2.2_mt", hub_interface="basher_6bolt", face="monster_beetle", hex_across_flats=14.0, wheel_offset=0.0, exploded=0.0, web_style="spoked", spec=None, profile=None, **spec_overrides) -> list[tuple[cq.Workplane, str, str]]` for `vibe_cading/tools/view.py --assembly`.
   - **`RcWheel`** preview/contract composite class exposing `.barrel`, `.face`, `.hub`, and `.solid` (built as a **3-body `cq.Compound`**, never `.union()`, avoiding OCCT coincident-face hazards across `Z = 0` / `Z = +web_thickness` and supporting `exploded: float = 0.0` so all 6 visual contracts register cleanly in `visual_contracts.toml`). Not a single-solid `build.toml` target; only `WheelBarrel`, `MonsterBeetleFace`, and `WheelHub` are single-solid printable parts.

---

## Special Considerations (Printability, Tolerances, Assembly)

- **Print orientation:**
  - `MonsterBeetleFace`: Prints flat at `Z = 0` (bottom of hub boss on bed) with dish rising in `+Z`; minimal/zero supports (cone angle ~55° from horizontal is well within FDM overhang limits!). Can be printed in contrasting silk gold PLA/PETG while Barrel and Hub print in tough PETG / ASA / PA-CF.
  - `WheelHub`: Prints upside-down (`-Z` flange on bed or `+Z` boss down with flat shoulder); zero supports needed when flipped onto its rear face (`Z = -hub_thickness`).
  - `WheelBarrel`: Prints vertically along Z with one simple flat support block under the recessed `Z = 0..6.0` web (pops out cleanly from the wide `48.4 mm` open bore).
- **Hardware per wheel (`Basher6Bolt`):** Six `M3 × 16 mm` (or `M3 × 18 mm` for positive offsets) ISO 4762 socket-head cap screws. Total grip length through Face floor (`2.0 mm` under counterbore) + Barrel web (`6.0 mm`) = `8.0 mm`, leaving `8–10 mm` direct thread engagement into the Hub.
- **Tolerance profiles:** Zero hardcoded magic clearances — all fits read `get_profile(profile)`:
  - Face-in-rabbet radial/axial, axle bore, hex socket, bolt clearance & counterbore → `profile.free`
  - 6-lobe torque pocket & SLW center pilot → `profile.slip`
  - Direct self-tapping M3 / 4-40 screw pilot holes → `profile.press`
- **Caliper tuning before final print:** Per [`tmp/rc_wheel_research.md`](../../tmp/rc_wheel_research.md), measure actual tire bead (e.g. JConcepts Renegades Jr. 2.2") and override `outer_bead_dia`, `bead_groove_depth`, `bead_groove_width`, `width` if needed.

---

## Implementation Plan

- [x] **T1 (Architecture check — TL review):** Independent fresh-context TL reviewed architecture (`APPROVE-WITH-CONDITIONS`); all 6 structural conditions folded into Data & Interface Contracts and Tests below.
- [x] **T2 (`specs.py` + `hub_interfaces.py`):** Implement `WheelSpec`, `WHEEL_PRESETS`, `resolve_wheel_spec`, `validate_spec_with_hub`, `@runtime_checkable HubInterface`, `Basher6BoltInterface`, `SlwInterface`, and shared `ClearanceHole`/`CounterboreHole` bolt-circle helper.
- [x] **T3 (`barrel.py`):** Implement `WheelBarrel` with revolved 2-step glue bead (supporting dual-diameter SCT), outer rabbet, `spoked` (12-rib Y-truss) & `solid` web modes, radial vents, and hub torque pocket.
- [x] **T4 (`faces/protocol.py` + `faces/monster_beetle.py`):** Implement `@runtime_checkable WheelFace` protocol, `WHEEL_FACES` registry + `resolve_wheel_face`, and `MonsterBeetleFace` with scalable hole rings, raised counterbored center hub ring, and axially cleared perimeter rabbet seat.
- [x] **T5 (`hub.py`):** Implement `WheelHub` with `12 mm` / `14 mm` / custom `hex_across_flats`, intuitive `wheel_offset`, minimum-thickness & thread-engagement guardrails, SLW axial-step guard, direct-tap M3/4-40 pilots, and `demo()` classmethod.
- [x] **T6 (`assembly.py` + `__init__.py`):** Implement `RcWheel` (3-body compound + `exploded` support + `face` polymorphism) and `assemble()` for `view.py --assembly`.
- [x] **T7 (Tests & Validation):** Write `tests/test_rc_wheels.py` covering topology, `isinstance` protocol compliance, zero seated interference (+ positive control), 5° rotational torque-clutch kinematics, section-slice checks, both hub interfaces, both hex sizes, presets (`2.2_mt`, `1.9_crawler`, `2.8_mt`, `2.2_3.0_sct`), and negative/positive offsets.
- [x] **T8 (Visual Contracts, Engine API & Full-Scale Gate):** Regenerated all 6 visual contract SVGs from implemented `RcWheel` via `preview.py`, registered rows in `visual_contracts.toml`, refreshed `vibe_cading/engine_api.json` (`gen_engine_api.py` + `validate_engine_api.py`), bumped `[project].version` to `0.4.0` in `pyproject.toml`, passed `check_visual_contract_freshness.py` (39/39), `check_no_main_blocks.py`, `check_dead_code.py`, `check_doc_links.py`, and full `pytest` (899 passed); `build.toml` intentionally untouched pending explicit user approval.

---

## Tests

| # | Test description | Expected assertion | File / location |
|---|---|---|---|
| 1 | Single-solid topology for `WheelBarrel`, `MonsterBeetleFace`, `WheelHub` across `Basher6Bolt` & `SLW`, `spoked` & `solid` webs | `len(part.solid.solids().vals()) == 1` for every variant | `tests/test_rc_wheels.py` |
| 2 | Seated assembly zero-interference + positive control (`Basher6Bolt` 14 mm & `SLW` 12 mm) | `Face ∩ Barrel == 0`, `Barrel ∩ Hub == 0`, `Face ∩ Hub == 0` (`< 1e-3 mm³`); shifting Hub `+1.0 mm` yields `> 50 mm³` | `tests/test_rc_wheels.py` |
| 3 | Torque-interlock kinematic engagement (rotational check on `Basher6Bolt`) | Rotating Hub by `5°` around Z produces nonzero interference `Barrel ∩ Hub > 10 mm³` (proves 6-lobe clutch carries torque, not just seated shape) | `tests/test_rc_wheels.py` |
| 4 | Section-slice internal cavity verification (`Y = 0` & `30°` bolt plane) | Rabbet ledge at `Z = 15.5`, torque pocket depth `3.20`, hex floor at `Z = -3.80`, `14 mm` hex flat-to-pilot wall `≥ 2.2 mm` | `tests/test_rc_wheels.py` + `section_slicer.py` |
| 5 | Offset sweep (`offset = -2.0, 0.0, +6.0, +12.0, +18.0`) | Hub bounding box `zmin` shifts linearly by `-offset`; invalid extreme negative offset raises `ValueError` | `tests/test_rc_wheels.py` |
| 6 | Generalization presets (`1.9_crawler`, `2.2_mt`, `2.8_mt`, `2.2_3.0_sct` stepped inner/outer bead) | Outer/inner bead diameters & widths match preset specs; all parts remain valid single solids | `tests/test_rc_wheels.py` |
| 7 | `SLW` + `14 mm` hex clash protection & protocol compliance | `SlwInterface().check_hex_clearance(14.0)` returns `fits_coplanar=False`; `WheelHub(hex_across_flats=14.0, hub_interface="slw", wheel_offset=10.0)` steps hex axially behind bolts with single solid & intact wall; `isinstance` passes for `HubInterface` and `WheelFace` | `tests/test_rc_wheels.py` |
| 8 | **Pre-merge Representative-Scale Verification** | `gen_engine_api.py` + `validate_engine_api.py`, `check_visual_contract_freshness.py`, `check_no_main_blocks.py`, `check_dead_code.py`, `pytest`, `flake8`, and `python3 build.py` complete with exit 0 | CI / CLI pre-merge gate |

---

## Success Criteria
1. All three components (`WheelBarrel`, `MonsterBeetleFace`, `WheelHub`) build as single contiguous solids with `0.000 mm³` seated interference and positive torque-clutch engagement under `5°` Hub rotation.
2. Both `Basher6Bolt` (12 mm & 14 mm hexes) and `SLW` (12 mm hex + stepped 14 mm hex) work through the same `HubInterface` protocol.
3. Both staggered rings of 6 holes on `MonsterBeetleFace` are 100% unobstructed see-through over the default `spoked` Barrel web (verified in `bottom`/`top` SVG).
4. Changing `preset` or `outer_bead_dia` / `inner_bead_dia` / `width` cleanly regenerates valid wheels across 1.9", 2.2", 2.8", and stepped 2.2/3.0 SCT sizes.
5. Visual contract SVGs regenerate byte-identically from the implemented classes and pass `check_visual_contract_freshness.py`.

---

## Out of Scope
- **Pro-Line 6×30 hub interface:** Explicitly excluded to avoid potential IP/legal concerns with proprietary commercial hub patterns.
- Beadlock outer clamp rings and multi-piece tire clamping barrels (architecture leaves room for a future `BeadlockBarrel` without changing `WheelFace` or `WheelHub`).
- Additional face styles beyond `MonsterBeetleFace` (e.g., 5-spoke, turbine, steelie — trivial plug-ins to `WheelFace` in follow-up PRs).
- Front free-spinning bearing hubs (`5×11×4` / `MR85`) and vintage Tamiya 5-pin rear hubs (follow-up `WheelHub` variants).
- Tire / foam modeling.

---

## Known Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Direct self-tapping M3 threads in FDM plastic stripping after repeated hub swaps | Use `≥7.5 mm` thread depth, `2.60 mm + press.radial` pilot bore (`2.68 mm` on `fdm_standard`), and let the 6-lobe torque clutch carry 100% of drive shear so screws only hold axial preload. |
| JConcepts Renegades Jr. (or other 2.2" tire) bead lip differing slightly from nominal 2-step groove | All glue-channel parameters (`outer_bead_dia`, `bead_groove_depth`, `bead_groove_width`, `bead_seat_width`, `width`) are top-level constructor overrides; recommend printing a quick 8 mm rim-ring slice test before printing all 4 barrels. |
| `MonsterBeetleFace` hole diameters scaling too tight on smaller `1.9"` rims | Derive default hole pitch radii and diameters proportionally from available radial band `[r_boss_outer, r_in]` with explicit minimum web-wall validation. |
| Barrel web overhang during vertical FDM print | Web is a single flat horizontal ceiling at `Z = 0` inside an open `48.4 mm` bore — supports touch only one clean flat face and pop off cleanly; `solid` vs `spoked` both share this flat bottom datum. |

---

## Design Dialog Log

### Round 1
**Designer proposal:**
> Decompose RC wheel generator into Barrel, Face, and Hub; generalize across rim size (incl. stepped 2.2/3.0 SCT), vehicle category presets, bead type, and hex/offset; compare Vanquish SLW, Metric 6-Bolt Planar, and Pro-Line 6×30 (flagging 6×30 clash on 2.2" Monster Beetle).

**Requester challenge / contribution:**
> Requested sandwiching the main wheel barrel between the interchangeable Face and replaceable Hub using the **same 6 bolts**; wanted **both** SLW and basher/custom interface if possible; clarified this is for a custom truck using modern **12 mm or 14 mm hexes** (not vintage Tamiya Monster Beetle axles); confirmed 2.2" MT glue bead (`55.88 mm`, Renegades Jr. target) with caliper overrides.

**Resolution:**
> Adopted 3-piece bolt-clamped sandwich with outer perimeter rabbet support. Proved mathematically that 14 mm hex clashes radially with SLW (`8.26 mm` vs `8.46 mm`), driving our open metric **`Basher6Bolt`** interface (`22 mm` BCD, 6-lobe scalloped positive torque clutch, coplanar 12 & 14 mm hexes with `≥2.24 mm` walls) alongside `SlwInterface`. Designed 12-rib triangulated Y-spoke barrel web routed along `15°/45°/...` so both staggered rings of 6 Monster Beetle holes remain 100% see-through.

### Round 2
**Designer proposal:**
> Confirmed spoked vs solid barrel web default, hub screw anchoring (captive nut vs heat-set insert vs direct self-tap), and branch placement.

**Requester contribution:**
> Selected **spoked** barrel web default (with solid option), **direct self-tapping M3** into plastic (minimum hardware), and working on a feature branch in `rc-wheel-research`.

**Resolution:**
> Prototyped all 3 parts in `tmp/visualise_rc_wheel_generator.py`, verified `0.0000 mm³` seated interference (+ `379.94 mm³` positive control), verified internal cavities with `section_slicer.py` (which caught & fixed a `1.1 mm` boss/inner-hole overlap), and exported visual contract SVGs for approval.

---

## Sign-off

### Author sign-off (drafting role — Step 3 termination)
- [x] Designer sign-off (prototype geometry, interference checks, section slice, and visual contracts verified)
- [x] Requester sign-off (approved as-is 2026-12-09; Pro-Line 6×30 explicitly excluded for IP hygiene)
- [ ] TL sign-off (scheduled at T1 before production implementation)

### Independent reviewer sign-off (fresh-context — Step 3.5 termination)
- [ ] Independent TL
- [ ] Independent Developer

---

## Implementation Status
- [x] All Implementation Plan tasks completed (T1–T8 marked `[x]`)
- [x] Test suite executed — result: `20/20` in `tests/test_rc_wheels.py`; `899 passed, 1 skipped, 10 xfailed` full repo; `39/39` visual contracts fresh
- [x] No new static-check errors (`engine_api` schema 1.1 OK, `check_no_main_blocks` OK, `check_dead_code` clean, `check_doc_links` OK; `flake8` binary not installed in container)
- Developer note: Implemented `vibe_cading/rc/wheels/` (`specs.py`, `hub_interfaces.py`, `barrel.py`, `faces/`, `hub.py`, `assembly.py`) applying all 6 TL architectural conditions; adjusted `1.9_crawler` preset dish (`front_projection=11.0`, `web_thickness=5.0`) and `_MIN_COPLANAR_HEX_WALL=0.95` to match real-world SLW 12 mm coplanar wall (`1.04 mm`) vs 14 mm clash (`0.04 mm`).

---

## Post-Implementation Sign-Off

### TL Review
- [x] **TL sign-off**
- **Verdict:** **APPROVE** (fresh-context post-implementation architectural re-review, Phase 4 / Step 5 Phase B)
- **Architectural invariants verified directly from source & live checks:**
  - **Zero-datum consistency & multi-part boundaries:** `WheelBarrel` (`Z = 0` Barrel–Hub mating plane, `Z ∈ [-28.0, +20.0]` on `2.2_mt`), `MonsterBeetleFace` (`Z = 0` Face–Barrel mating plane, flat print-bed datum, assembled at `(0, 0, spec.web_thickness)`), and `WheelHub` (`Z = 0` mating shoulder, `Z ∈ [-hub_thickness, 0]` body + `Z ∈ [0, +interlock_depth]` interlock) all align cleanly. All three printable parts assert single-solid topology (`len(part.solids().vals()) == 1`); `RcWheel.solid` composes a 3-body `cq.Compound` (never `.union()`) with `exploded` support.
  - **Protocol & registry contracts:** `@runtime_checkable` `HubInterface` (`hub_interfaces.py:101`) and `WheelFace` (`faces/protocol.py:28`) are strictly polymorphic — all `name == "slw"` special cases are eliminated via `SlwInterface.center_bore_diameter = 11.5` (distinct from `pilot_diameter = 12.70`) and `HubInterface.bolt_entry_z` (`3.0` on `Basher6BoltInterface`, `0.0` on `SlwInterface`). Registry types are widened (`dict[str, type[HubInterface]]`, `dict[str, Callable[..., WheelFace]]`), and `resolve_wheel_spec` / `validate_spec_with_hub` are centralized in `specs.py`.
  - **Tolerance-profile plumbing & bolt/cavity guardrails:** Zero hardcoded clearances — `MonsterBeetleFace` derives `r_outer_face`, `r_center_bore`, and `cone_r_end` from `tol.free.radial`, anchors its outer rim lip flat across `[cone_r_end, r_outer_face]` at `z_rabbet_local + tol.free.axial` (zero intrusion into `[9.50, 9.70]`), and clears the M3 counterbore from the boss top bevel (`r_boss_outer - 0.4 = 14.00 > 13.90`). Through-bolts and counterbores reuse `ClearanceHole` / `CounterboreHole`. `WheelHub` stepped thread-engagement guardrail measures `self._hub.bolt_entry_z - z_bolt_bottom` (`hub.py:166,241`), accurately rejecting insufficient offsets (`0.0`, `1.0`) on 14 mm SLW.
  - **`engine_api.json` schema 1.1 & metadata:** Public constructors use inline `Literal[...]` annotations and string literal defaults; `engine_api.json` emits accurate `type`, `default`, and `allowed_values` across `RcWheel`, `WheelBarrel`, `MonsterBeetleFace`, `WheelHub`, and `WheelSpec` (`gen_engine_api.py --check` exit 0; `validate_engine_api.py` exit 0, `schema_version=1.1, 92 classes`, zero `null result_accessor` warnings on `rc.wheels`). `pyproject.toml` bumped to `0.4.0`; `build.toml` untouched.
  - **Hygiene, tests & visual contracts:** AGPLv3 headers present on all new files; `check_no_main_blocks.py`, `check_dead_code.py`, and `check_doc_links.py` all pass; `tests/test_rc_wheels.py` passes `20/20` including all 6 internal-cavity probes with positive controls, seated zero-interference (+ positive control), 5° torque-clutch kinematics, all 6 presets, and SLW 14 mm stepped-hub regression checks; `check_visual_contract_freshness.py` passes `39/39` (0 drifted, coverage gate PASS) with all 6 `RcWheel` SVGs registered in `visual_contracts.toml`.
- **Non-blocking observations (with predicted cost if deferred):**
  - **Radial vent-hole inboard origin (`barrel.py:276-286`):** Vent cylinders start at `X = 0` at `z_vent = s.z_mid()`. Safe for all 6 shipped presets (`z_mid ∈ [-4.0, -2.0]`), but a custom `WheelSpec` with `front_projection >= width / 2.0` (`z_mid() >= 0`) would drill through the central hub boss; starting the vent cylinder at `min(outer_inner_radius(), inner_inner_radius()) - 2.0` would bound the inboard side cleanly *(predicted cost if deferred: affects only extreme custom positive-dish specs with `front_projection >= width / 2.0`; zero impact on shipped presets; 2-line fix)*.
  - **Stale type-alias names in prose docstrings:** `barrel.py:64`, `faces/monster_beetle.py:74`, `hub.py:86`, and `assembly.py:60,71` still reference `PresetName` / `WebStyle` in NumPy parameter docs *(predicted cost if deferred: cosmetic docstring wording only; zero runtime or schema impact)*.
  - **`front_projection` (`WheelSpec`) and `exploded` (`RcWheel`) emit `"units": null` in `engine_api.json`** *(predicted cost if deferred: minor metadata omission on two secondary params)*.

### Human Final Approval
- [x] **Human approved** for merge / release
- **Post-render Round 3 revision (2026-12-09):** Flattened `MonsterBeetleFace` to a recessed 6-hole flat disc (`6.5 mm` thick + `1.5 mm` central nut collar, matching CNC Monster Beetle reference photo), switched `Basher6BoltInterface` to `24.0 mm` BCD with `default_bolt_direction="rear"` (hub-side recessed M3 counterbore tunnels into `5.0 mm` blind direct-tap M3 holes on Face back, leaving `1.5 mm` unbroken show face with zero visible screws; `SlwInterface` keeps `"front"` default for off-the-shelf tapped CNC SLW hubs), simplified `WheelBarrel` spoked web to 6 straight radial spokes aligned behind the 6 solid lands, and resolved TL's non-blocking notes (bounded vent holes inboard of inner barrel bore; cleaned docstring type names). Re-verified `20/20` unit tests (including unbroken front-skin & rear-tunnel cavity probes), `39/39` visual contracts fresh, and `engine_api.json` schema 1.1 clean.
- **Post-render Round 4 revision (2026-12-10):** Restored the inner ring of 6 small staggered cutouts on `MonsterBeetleFace` (`small_hole_diameter`: auto `3.37 mm` at `0°, 60°, ...`, `R = 13.79 mm`, hugging the central nut collar; outer large cutouts `6.48 mm` at `30°, 90°, ...`, `R = 19.68 mm`, outside the M3 taps and narrowed Barrel 6-lobe interlock boss `lobe_radius=3.05` / `body_lobe_radius=4.9`), updated `WheelBarrel` spoked web to 12 straight radial ribs (`15°, 45°, ...`, `2.3 mm` wide) so all 12 cutouts remain 100% open see-through, and verified `20/20` tests (including dual-ring see-through probes + positive controls), `39/39` visual contracts fresh, and `engine_api.json` schema 1.1 clean.
- **Post-render Round 5 revision (2026-12-10, 4S basher hardening):** Defaulted `web_style="solid"` across `WheelBarrel`, `RcWheel`, and `assemble()` (`"spoked"` kept as explicit option), thickened barrel `web_thickness` across all presets (`8.0 mm` on `2.2_mt`/`2.8_mt`, `7.0 mm` on `2.2_3.0_sct`, `6.5 mm` on `2.2_buggy_rear`/`2.2_crawler`, `6.0 mm` on `1.9_crawler`), added `rear_gusset_size` (`3.5 mm` 45° rear web-to-barrel gusset ring on `2.2_mt` cleared radially from `WheelHub`), deepened `Basher6BoltInterface.interlock_depth` to `4.0 mm` (`barrel_boss_wall=1.60 mm`), and thickened default `MonsterBeetleFace.face_thickness` to `7.0 mm` (`5.5 mm` blind M3 engagement). Re-verified `20/20` tests (including rear gusset solid/void probes), `39/39` visual contracts fresh, and `engine_api.json` schema 1.1 clean.
- **Post-render Round 6 revision (2026-12-10, optional vent holes):** Exposed explicit `vented: bool = True` on `WheelBarrel`, `RcWheel`, and `assemble()` (default on, keeping `2 × Ø 2.5 mm` radial drum vents; passing `vented=False` seals the barrel drum unbroken for tire-venting setups without mutating `WheelSpec`, while rejecting contradictory `vented=False` + `vent_holes > 0` overrides).
- **Post-render Round 7 revision (2026-12-10, 2-piece monolithic rim + genuine Monster Beetle geometry):** Refactored from the 3-piece sandwich (`WheelBarrel` + separate `WheelFace`) into a **2-piece decoupled generator** combining monolithic printable 1-piece [`WheelRim`](../../vibe_cading/rc/wheels/rim.py) (revolved tire barrel + pluggable `WheelFace` fused via `WheelFace.build_web_solid()`) with replaceable [`WheelHub`](../../vibe_cading/rc/wheels/hub.py) (while keeping generator modules cleanly decoupled). Updated [`MonsterBeetleFace`](../../vibe_cading/rc/wheels/faces/monster_beetle.py) to match the genuine original Tamiya Monster Beetle reference: **6 outer half-circle cutouts** flush against the inner rim wall (`30°, 90°, ...`), **6 staggered inner full round holes** (`0°, 60°, ...`), a true **`12.0 mm` deep dish** on `2.2_mt`, and **6 functional front-entry lug bolts** (`21.0 mm` BCD M3 on `Basher6Bolt`, `4-40` on `SLW`) clamping the rim to the hub. Added an automatic internal **5.0 mm axle-nut boss recess** (`Ø 12.40 mm` well on `Basher6Bolt`) inside `WheelHub` so standard 1/10 stub axles keep full M4 locknut thread engagement across all positive offsets.
- **Post-render Round 8 calibration (2026-12-10, photo-matched ring proportions):** Calibrated [`MonsterBeetleFace`](../../vibe_cading/rc/wheels/faces/monster_beetle.py) directly against the three golden Tamiya Monster Beetle reference photos and beveled the inner front rim lip in [`WheelRim`](../../vibe_cading/rc/wheels/rim.py): **Ø 10.60 mm** outer half-circles centered directly on `R_in` (`30°, 90°, ...`, flush against the inner barrel wall), **Ø 6.40 mm** middle full round holes at **`R = 15.80 mm`** (`0°, 60°, ...`), and flush **6× M3** front lug-bolt counterbores (`collar_height=0.0` default with `web_thickness=8.5 mm` on `2.2_mt`/`2.8_mt` and `8.0 mm` on remaining presets for `>= 1.60 mm` clamping flange).
- **Post-render Round 9 refinement (2026-12-10, M4 pass-through bore & proud lug bolts):** Shrunk `center_bore_diameter` to **`Ø 5.2 mm`** (`5.60 mm` printed M4/5 mm stub-axle pass-through bore) and removed the hub nut well so a standard **M4 flange locknut seats directly on top of the rim face** (`5.30 mm` clamped stack from `WheelHub` `hex_roof_z = -0.30 mm` across a `5.0 mm` hex). Added `recess_bolts: bool = False` on [`MonsterBeetleFace`](../../vibe_cading/rc/wheels/faces/monster_beetle.py) replacing counterbore pockets with clean **`Ø 3.80 mm`** through-holes for proud scale lug bolts, slimming [`WheelSpec`](../../vibe_cading/rc/wheels/specs.py) `web_thickness` to **`5.0 mm`** (`13.5 mm` deep dish on `2.2_mt`, `2.30 mm` ceiling above the `2.5 mm` `Basher6Bolt` 6-lobe clutch).
- **Post-render Round 10 hardening (2026-12-10, 4S structural upgrade & unvented default):**
  - Hardened [`WheelSpec`](../../vibe_cading/rc/wheels/specs.py) defaults and all six `WHEEL_PRESETS` (`2.2_mt`: `web_thickness=6.0 mm`, `front_projection=19.0 mm`, `rear_gusset_size=4.5 mm`, unified `z_mid() == -5.0 mm` across all presets).
  - Upgraded [`Basher6BoltInterface`](../../vibe_cading/rc/wheels/hub_interfaces.py) to `interlock_depth=2.8 mm` (`3.00 mm` roof ceiling above the pocket, ~2.2× stiffer than prior `2.30 mm`) and carved a **`Ø 11.0 mm` M4 axial compression pad** (`<= 0.05 mm` axial gap above hub top) inside `build_barrel_pocket_cutter()` while keeping `0.000 mm³` interference across `fdm_standard`, `petg`, `resin_precise`, and `cnc`.
  - Enabled [`WheelHub`](../../vibe_cading/rc/wheels/hub.py) `hex_depth=None` dynamic resolution via `HubInterface.default_hex_depth` (`5.5 mm` on `Basher6Bolt` for Arrma Granite 3S `6.1 mm` hexes with `hex_roof_z = +0.70 mm` preserving the `5.30 mm` M4 clamp stack; `4.5 mm` on `SlwInterface`), enforcing `max_hex_roof_z` (`1.0 mm` / `-0.1 mm`) rather than forcing `hex_roof < 0`.
  - Defaulted `vented: bool = False` across [`WheelRim`](../../vibe_cading/rc/wheels/rim.py), [`RcWheel`](../../vibe_cading/rc/wheels/assembly.py), and `assemble()`, and capped [`WheelRim`](../../vibe_cading/rc/wheels/rim.py) inner front-lip bevels to an exact support-free **`45°`** (`2.0 × 2.0 mm` on `2.2_mt`).
- **Post-render Round 11 revision (2026-12-10, conventional hub-clamped M4 wheel nut & direct hub height):** Switched [`Basher6BoltInterface`](../../vibe_cading/rc/wheels/hub_interfaces.py) and [`SlwInterface`](../../vibe_cading/rc/wheels/hub_interfaces.py) to open rim center wrench bores (`Ø 12.2 mm` / `12.50 mm` printed on `Basher6Bolt`, `Ø 11.2 mm` / `11.50 mm` printed on `SLW`), removed the obsolete barrel compression pad, and added an invariant **`3.20 mm`** M4 clamping floor directly on [`WheelHub`](../../vibe_cading/rc/wheels/hub.py) (`nut_seat_z = hex_roof_z + 3.2 mm`: raised `Ø 12.0 mm` central nut boss at `Z = +3.90 mm` for zero-offset `Basher6Bolt` and recessed coaxial nut well via `hub_nut_well_diameter` at positive offsets), decoupling rim web thickness from axle clamping and adding `2.1 mm` of extra M4 thread engagement. Also exposed direct `hub_height: float | None = None` on [`WheelHub`](../../vibe_cading/rc/wheels/hub.py), [`RcWheel`](../../vibe_cading/rc/wheels/assembly.py), and `assemble()` so inboard hub length (`Z ∈ [-hub_height, 0]`) can be specified directly alongside `wheel_offset`.

---

## Independent TL Review

- **Verdict:** **APPROVE-WITH-CONDITIONS**
- **Reviewer:** Independent TL (fresh-context architectural review, Step 3.5 / T1)
- **Summary:** The core 3-piece bolt-clamped sandwich decomposition (`WheelBarrel`, `WheelFace` / `MonsterBeetleFace`, `WheelHub`), `vibe_cading/rc/wheels/` package layout (sibling to `rc/hex_hub_bearing/` and `rc/servo/`), zero-datum conventions (`Z = 0` at Barrel–Hub / Face–Barrel mating planes, `+Z` outboard / `-Z` inboard matching existing `vibe_cading/rc/`), and tolerance-grade mapping (`free` / `slip` / `press`) are architecturally sound. Apply the six concrete structural conditions below to the brief before starting T2 implementation.

### Conditions

1. **Repair `HubInterface` protocol contract (separate hub body from interlock, normalize `profile` defaults, reuse hole cutters):**
   - Decorate `HubInterface` with `@runtime_checkable` (matching `CutterProtocol`, `ScrewProtocol`, `NutProtocol`, `JointProtocol`).
   - Replace `build_hub_boss(z0: float, height: float)` with two zero-datum-anchored methods:
     - `build_hub_body(thickness: float) -> cq.Workplane` occupying `Z ∈ [-thickness, 0]` (outer hub envelope containing the bolt circle and hex socket), and
     - `build_hub_interlock(overlap: float = 0.5) -> cq.Workplane` occupying `Z ∈ [-overlap, +interlock_depth]` (positive torque clutch / pilot unioned onto the hub body, mirroring `JointProtocol.male(overlap)`).
     *Rationale:* conflating hub body and interlock breaks `SlwInterface`, whose `Ø 12.70 mm` pilot is narrower than its `16.92 mm` BCD and a `12 mm` hex's `Ø 14.1 mm` corners.
   - Add `bolt_positions() -> list[tuple[float, float]]` and update `build_barrel_boss_ring(web_thickness: float, profile: ToleranceProfile | str | None = None) -> cq.Workplane` so boss wall clearance tracks `profile.slip.radial`.
   - Every profile-accepting method (`bolt_clearance_dia`, `bolt_head_dims`, `bolt_tap_dia`, `build_barrel_pocket_cutter`, `build_barrel_boss_ring`, `check_hex_clearance`) must default `profile: ToleranceProfile | str | None = None` and normalize through a shared `_resolve_profile()` helper (mirroring `vibe_cading/mechanical/holes.py` — calling `get_profile()` directly on a `ToleranceProfile` raises `TypeError` because the dataclass is unhashable). Also ensure `SlwInterface`'s pilot pocket depth includes `+profile.slip.axial` (`2.00 + slip.axial`) so the pilot tip cannot bottom out before the `Z = 0` shoulder seats.
   - Implement through-bolt clearance and Face counterbore cuts via `vibe_cading.mechanical.holes.ClearanceHole` / `CounterboreHole` (or a shared bolt-circle helper wrapping them) rather than hand-rolled extrusions, inheriting tested overcut and recess-direction invariants.
   - Update Test #7 to call `SlwInterface().check_hex_clearance(14.0)` (instance method with default `profile=None`).

2. **Specify the `WheelFace` protocol contract explicitly and wire polymorphic face plug-in into `RcWheel` / `assemble()`:**
   - Define `@runtime_checkable class WheelFace(Protocol)` in `faces/protocol.py` with:
     - `@property def solid(self) -> cq.Workplane: ...` (`Z = 0` at Face–Barrel mating plane, extending in `+Z`),
     - `@property def spec(self) -> WheelSpec: ...`,
     - `@property def hub_interface(self) -> HubInterface: ...`.
   - Add `face: str | WheelFace = "monster_beetle"` (backed by a `WHEEL_FACES` registry + `resolve_wheel_face(...)`, mirroring `resolve_hub_interface`) to both `RcWheel.__init__` and `assemble()`, validating that a passed `WheelFace` instance matches the assembly's `spec` and `hub_interface`. This gives `WheelFace` both internal polymorphic dispatch and zero-edit contributor extensibility (Dual-Lens Rule).

3. **Fix `WheelSpec` cross-contract validation and centralize spec resolution:**
   - Remove `inner_radius > hub_boss_radius` from `WheelSpec.__post_init__` (`WheelSpec` has no `hub_boss_radius` field — that belongs to `HubInterface.min_boss_radius`). Move it to a shared `validate_spec_with_hub(spec: WheelSpec, hub_interface: HubInterface)` helper called by `WheelBarrel`, `WheelFace`, and `WheelHub`.
   - Provide a single `resolve_wheel_spec(preset, spec=None, overrides=None) -> WheelSpec` helper in `specs.py`. Give `WheelBarrel`, `MonsterBeetleFace`, `WheelHub`, and `RcWheel` an explicit `spec: WheelSpec | None = None` parameter alongside `preset` (raising `ValueError` if both `spec` and a non-default `preset` are supplied), and validate any `**spec_overrides` keys strictly against `WheelSpec` dataclass fields (raising `TypeError` on unknown keys).
   - Keep data-carrier / strategy classes (`WheelSpec`, `Basher6BoltInterface`, `SlwInterface`) free of `>= 2` public `@property` methods without `.solid` (use plain methods or `_`-prefixed helpers for derived dimensions like `inner_radius()`) so `vibe_cading/tools/engine_api/extractor.py` does not emit `result_accessor: null` warnings in `validate_engine_api.py`.

4. **Compose `RcWheel.solid` as a multi-body compound (not `.union()`) and support `exploded` for visual contracts:**
   - Build `RcWheel.solid` via `cq.Workplane().add(...)` / `cq.Compound.makeCompound([...])` — **never `.union()`**. Unioning three parts engineered for `0.000 mm³` seated interference across coincident mating planes (`Z = 0`, `Z = +web_thickness`) is an OCCT coincident-face hazard and breaks exploded views.
   - Accept `exploded: float = 0.0` on `RcWheel.__init__` (matching `assemble()`) so `visual_contracts.toml` can register all 6 tracked `2026-12-09-rc-wheel-generator_design_*.svg` files — including `_exploded_iso_bot_ne.svg` via `[contract.params] exploded = ...` — without adding an exemption to `COVERAGE_EXEMPT_UNREGISTERED` in `check_visual_contract_freshness.py`.
   - Document `RcWheel` as a 3-body preview/contract composite (not a single-solid `build.toml` target; only `WheelBarrel`, `MonsterBeetleFace`, and `WheelHub` assert single-solid topology and are independently exportable per §Multi-Part Assemblies).

5. **Align public signatures and T8/CI gates with `engine_api` (schema 1.1) and existing `vibe_cading/rc/` conventions:**
   - **Unit-inferable / consistent parameter names:** Rename `_dia` and non-matching length params in `WheelSpec` and constructors to match `extractor.py`'s `_MM_SUFFIXES` / `_MM_BARE_NAMES` and existing `vibe_cading/rc/` classes (`FreespinHexHub`, `HexHubNut`, `HexHubWithBearing`): `outer_bead_diameter`, `inner_bead_diameter`, `vent_hole_diameter`, `inner_hole_diameter`, `outer_hole_diameter`, `barrel_wall_thickness`, `rabbet_step_width`, `axle_bore_diameter`, `wheel_offset` (bare `offset` emits `units: null`), and `hex_across_flats` (matching existing `rc/` hex classes).
   - **Closed enums & extractor limits:** Annotate `preset: Literal["2.2_mt", "2.2_buggy_rear", "2.2_crawler", "1.9_crawler", "2.8_mt", "2.2_3.0_sct"] = "2.2_mt"` and `web_style: Literal["spoked", "solid"] = "spoked"` (with optional `_VALUE_DOC`) so schema 1.1 emits `allowed_values`; keep `hub_interface: str | HubInterface = "basher_6bolt"` and `face: str | WheelFace = "monster_beetle"` as plain unions (not `Literal[...] | Protocol`, which `_split_literal` does not unwrap). Do **not** use keyword-only args (`*`) in public constructors (`extractor.py` ignores `kwonlyargs` as well as `**kwargs`).
   - **Missing CI gates in T8 / Tests row 8:** Add (a) `python3 vibe_cading/tools/gen_engine_api.py` + `python3 vibe_cading/tools/validate_engine_api.py` (committing refreshed `vibe_cading/engine_api.json`), (b) bumping `[project].version` in `pyproject.toml` in the same PR (enforced by `.github/workflows/engine-api.yml` `version-bump-guard`), (c) `python3 vibe_cading/tools/check_dead_code.py`, (d) AGPLv3 headers on all new `.py` files (checked by `build.py`), and (e) `isinstance(..., HubInterface)` / `isinstance(..., WheelFace)` protocol compliance assertions in `tests/test_rc_wheels.py`.

6. **Pin down axial rabbet clearance and `WheelHub` minimum-thickness guardrails:**
   - Explicitly anchor `MonsterBeetleFace`'s outer rim lip bottom at local `Z = (front_projection - web_thickness - rabbet_depth) + profile.free.axial` so the Face cannot over-constrain or bottom out on the Barrel rabbet ledge before the central hub boss clamps flat at `Z = 0`.
   - Document `WheelHub`'s exact `hub_thickness` derivation (`z_mid = spec.front_projection - spec.width / 2.0`; nominal hex floor at `z_mid - wheel_offset`, deepened by `+profile.free.axial`) and raise `ValueError` whenever either the axle-nut floor (`-hex_floor_z < min_axle_seat_thickness`, e.g. `2.0 mm`) or bolt thread engagement (`hub_thickness < min_thread_depth`) is violated — preventing silent thin-wall failures on shallow-dish presets or excessive negative offsets.
