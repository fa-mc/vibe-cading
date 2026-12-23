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
| `spring_seat_washer.py` / `SpringSeatWasher` | Converts `ShaftBody`'s 44° flare into a dead-flat horizontal spring seat at `Z_world = 14.40 mm`. Prints flat spring-seat face on bed (`Z = 0`, `1.00 mm` = 5 layers), mating ~43° inner cone UP. |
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

| File | Description |
|---|---|
| `sg90/servo_mount.py` | Full two-piece mount (`ServoMountBase`, `ServoMountClamp`, `ServoMountAssembly`) capturing both servo tabs via vertical dovetail locks. |
| `sg90/servo_mount_half.py` | Single-piece loose-fit housing (`ServoCase`). |

Both housings share the `24 × 24 × 21.2 mm` outer shell, all side-wall and
top-face 8 mm LEGO Technic pin/axle holes (top holes `Z = 13.2 -> 21.2 mm`),
and the updated internal shaft pocket (`Z = 20.20 mm` spring ceiling -> `1.00 mm`
/ 5-layer roof, `R = 3.75 mm` top exit bore clearing the `R = 3.60 mm`
`ShaftBody` barrel).
