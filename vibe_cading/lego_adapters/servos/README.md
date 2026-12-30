# Servo Mounts & Compliant Servo Saver

Parametric housings and a support-free FDM 3-lobe compliant servo saver that
connect 9g RC micro-servos (Spektrum A370 `SPMSA370`, generic `SG90`) to Lego
Technic assemblies on the **8 mm stud grid**.

## Compliant 3-Lobe Servo Saver (`shaft_with_saver.py`)

Designed for support-free FDM printing (`0.4 mm` nozzle / `0.2 mm` layer height,
zero overhangs > 45°, zero OH5 ceilings, zero floating islands) using generic
metric compression springs (music wire / 65Mn, closed & ground ends,
`Ls <= 4.05 mm`):

- **Primary spring (default):** `1.0 × 10 × 8 mm` (`OD = 10.0 mm`, `ID = 8.0 mm`,
  free height `8.0 mm`, preload `2.20 mm` at rest)
- **Drop-in alternative:** `0.9 × 10 × 10 mm` (`OD = 10.0 mm`, `ID = 8.2 mm`,
  free height `10.0 mm`, preload `4.20 mm` at rest)

Both springs work in the `5.80 mm` assembled rest gap (`Z_seat = 14.40 mm` to
mount ceiling `Z_ceil = 20.20 mm`) with `4.40 mm` min compressed height at full
`1.40 mm` cam lift (`+0.35 to +0.90 mm` anti-bind margin above `Ls`).

| Module / Class | Role & Print Orientation |
|---|---|
| `cam_utils.py` | Shared spring & 3-lobe rounded-apex V-cam constants (`CAM_LOBES = 3`, `CAM_LIFT = 1.4 mm`, `alpha ~ 36.1°` at `r_m = 4.225 mm`), kinematic helpers, and exact zero-ripple ruled-BSpline V-cam cutters. |
| `shaft_crown.py` / `ShaftCrown` | Press-fits onto the servo spline (`servo_profile="SG90"` or `"SPMSA370"`). Prints spline-face down (`Z = 0`), 3-lobe cam UP, `R = 3.30 mm` centering pilot with 45° lead-in nose (`+0.60 mm` full-diameter engagement at max lift), 45° internal socket-to-screw cone, and `0.40 mm × 45°` B1 bed chamfers. |
| `shaft_body.py` / `ShaftBody` | Driven 3-lobe cam + Lego Technic cross-axle output (`profile`-resolved pilot bore and `TechnicAxleHole`). `.solid` ships flipped 180° print-ready (axle face on bed, 44° self-supporting flare, cam UP); `.assembled_solid()` returns upright assembly orientation (`Z_world = 10.30 -> 20.90 mm`). |
| `spring_seat_washer.py` / `SpringSeatWasher` | Converts `ShaftBody`'s 44° flare into a dead-flat horizontal spring seat at `Z_world = 14.40 mm`. Prints flat spring-seat face on bed (`Z = 0`, `1.40 mm` = 7 layers: `0.80 mm` base + `0.60 mm` 44° mating inner cone UP out to `R = 4.48 mm`; accepted M1 bevel-tip deviation: `0.47 mm > 1e` outer rim flat backed by the `1.05 mm` base ring). |
| `shaft_with_saver.py` | Re-exports `ShaftCrown`, `ShaftBody`, `SpringSeatWasher` and exposes `assemble()` for 3D assembly / kinematic inspection. |
| `shaft.py` / `Shaft` | Rigid single-piece servo-to-Lego axle adapter (no break-away clutch). |

Preview the assembled servo saver:

```bash
python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.lego_adapters.servos.shaft_with_saver
python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.lego_adapters.servos.shaft_with_saver --explode Z=6
```

**Assembly & clearance notes:**
- **Axial lift clearance:** At rest, `ShaftBody`'s `Ø 7.20 mm` barrel sits at
  `Z = 20.90 mm` (`0.30 mm` recessed below `ServoMountBase`'s `21.20 mm` top
  face). During break-away deflection (`1.40 mm` cam lift), the barrel rises
  `+1.10 mm` above the top face (`Z = 22.30 mm`), so keep the central shaft
  exit clear of closed Technic beams spanning the top face.
- **Crown retention:** Inside `ServoMountBase`, `ShaftCrown` is retained by its
  press-fit spline plus spring preload without a retaining screw (or with a 90°
  flat countersunk M2 screw / ultra-low `H <= 0.80 mm` wafer head; there is
  `0.80 mm` axial head room above the `Z = 4.20 mm` pilot roof before
  `ShaftBody`'s cross-axle ribs begin).

## Servo Housings (`sg90/`)

| File / Class | Description |
|---|---|
| `sg90/servo_mount.py` / `ServoMountOnePiece` | **Recommended 1-piece, glue-free** SG90 / Spektrum A370 housing (`24.0 × 34.4 × 21.2 mm`, `R = 4.0 mm` front & upper-rear corners, `R = 9.5 mm` curved rear tail) bridging the upper LEGO block to the `6.0 mm` rear tab block with a ruled **`≤ 45°` rear buttress** (`(Y=+6.4, Z=17.4) -> (Y=+16.8, Z=6.0)`), eliminating dovetails, glue, and the legacy cantilevered `Z = 6.0` corner step. Uses `TechnicPinHole(..., counterbore_ends="both", counterbore_chamfer="far")` on the 4 top blind pin holes (preserving both `1.0 mm` counterbores so 1-stud LEGO pin retention barbs lock in while eliminating all 4 OH5 annular ceilings) and plain round `TechnicPinHole(..., counterbore_ends="entry")` on the 4 horizontal side pin holes for authentic LEGO appearance — achieving **zero planar C1 overhangs**, **`0` C2 ceiling failures**, and zero floating islands across `fdm_standard` and `petg` (accepted OH3 circular side-hole crowns and pre-existing C3 front-corner side counterbore grazing remain). Accepts `profile: ProfileSpec = None` and optional `rear_corner_r`, captures both front (`Y = -14.3`) and rear (`Y = +13.5`) countersunk servo-tab screw holes, ships print-ready upside-down via `.solid` (flat top LEGO face on bed `Z = 0`, servo cavity UP), and exposes upright assembly coordinates via `.assembled_solid()`. Select in `shaft_with_saver.assemble(..., include_mount=True, mount_style="one_piece")`. |
| `sg90/servo_mount.py` / `ServoMountBase`, `ServoMountClamp`, `ServoMountAssembly` | **Upgraded 2-piece, support-free, glue-free** SG90 / Spektrum A370 housing (`24 × 24 × 21.2 mm` base with `R = 4.0 mm` upper corners transitioning via a support-free `<= 43.5°` rear-corner bevel at `Z = 7.2 -> 5.4 mm` into a straight `5.4 mm` lower rear skirt + flat-printing `5.4 mm` clamp arm with a flush flat front mating face at `Y = 6.4 + slip.radial`, `R = 9.5 mm` curved rear tail, and 45° countersunk rear tab screw hole). Interlocks mechanically via symmetric 45° horizontal Y-dovetail slots/rails (`0.8 mm` vertical neck land + exact 45° bevel `Z = 0.8 -> 2.0 mm`, full-length `>= 1.35 mm` outer slot walls all the way to `Y = 6.4 mm` meeting Clamp across a hairline `slip.radial` seam, `0.4 mm × 45°` tip lead-in chamfers, and `0.20 mm` B1 rail bed-edge relief) with compliant 45° tactile snap-detent bumps/recesses (`0.000 mm³` seated interference, positive `±Z` spring-thrust lock and `+Y` detent click, zero glue, zero legacy `Z = 6.0` cantilevers). `ServoMountBase` uses `TechnicPinHole(..., counterbore_ends="both", counterbore_chamfer="far")` on the 4 top blind pin holes (keeping both counterbores intact with zero OH5 ceilings) and plain round `TechnicPinHole(..., counterbore_ends="entry")` on the 4 horizontal side holes (keeping `>= 1.10 mm` solid dovetail roof), achieving **zero planar C1 overhangs** and **`0` C2 ceiling failures** on both `ServoMountBase.print_solid()` and `ServoMountClamp.solid` across `fdm_standard` and `petg`. Accepts `profile: ProfileSpec = None` across all three classes (`resolve_profile` forwarded to all LEGO Technic pin/axle bores and dovetail/mating clearances), keeps `ServoMountBase.solid` upright for backward compatibility while exposing bed-ready upside-down `ServoMountBase.print_solid()` and spaced bed-ready `ServoMountAssembly.print_plate()`. |
| `sg90/servo_mount_half.py` / `ServoCase` | Single-piece loose-fit housing (`24 × 24 × 21.2 mm`, front screw tab only). |

All housings share the `21.2 mm` total height, side-wall (`Y = 2.4, -13.6`, `Z = 9.2`, 1 stud deep with outer counterbore only) and top-face 8 mm LEGO Technic pin/axle holes (top holes `Z = 13.2 -> 21.2 mm`), and the updated internal shaft pocket (`Z = 20.20 mm` spring ceiling -> `1.00 mm` / 5-layer roof, `R = 3.75 mm` top exit bore clearing the `R = 3.60 mm` `ShaftBody` barrel). `ServoMountBase` and `ServoMountOnePiece` also open the rear secondary-gearbox zone (`Z = 4.5 -> 8.7 mm`) into a hollow `8.4 × 10.8 mm` corridor (`X ∈ [-4.2, +4.2]`, `Y ∈ [-5.6, +5.2]`) so 9g metal-gear servos (Spektrum A370, MG90S, etc.) seat freely without trimming while retaining full `7.8 mm` side LEGO pin sleeves and a solid `>= 1.2 mm` rear wall (`1.2 mm` on `ServoMountBase`, solid buttress on `ServoMountOnePiece`).
