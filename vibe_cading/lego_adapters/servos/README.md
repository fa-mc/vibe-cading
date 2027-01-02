# Servo Mounts & Compliant Servo Saver

Parametric housings and a support-free FDM 3-lobe compliant servo saver that
connect micro-servos (Spektrum A370 `SPMSA370`, generic `SG90`, and INJORA
`INJS2065` 7 kg / `INJS2065 PRO` 9 kg) to Lego Technic assemblies on the
**8 mm stud grid**.

## Compliant 3-Lobe Servo Saver (`shaft_with_saver.py`)

Designed for support-free FDM printing (`0.4 mm` nozzle / `0.2 mm` layer height,
zero overhangs > 45°, zero OH5 ceilings, zero floating islands) using generic
metric compression springs (music wire / 65Mn, closed & ground ends,
`Ls <= 4.05 mm`):

- **Primary spring (default):** `1.0 × 10 × 8 mm` (`OD = 10.0 mm`, `ID = 8.0 mm`,
  free height `8.0 mm`, preload `2.20 mm` at rest)
- **Drop-in alternative:** `0.9 × 10 × 10 mm` (`OD = 10.0 mm`, `ID = 8.2 mm`,
  free height `10.0 mm`, preload `4.20 mm` at rest)

Both springs work in the `5.80 mm` nominal assembled rest gap (`Z_seat = 14.40 mm` to
mount ceiling `Z_ceil = 20.20 mm` on SG90; `Z_seat = 16.40 mm` to
`Z_ceil = 22.20 mm` on INJS2065 7 kg when the crown bottoms on the spline tip at
nominal `Z = 6.90 mm`, or `~0.16–0.33 mm` wider on INJS2065 PRO where the crown
seats at `Z = 6.57–6.74 mm`) with `4.40 mm` min compressed height at full
`1.40 mm` cam lift (`+0.35 to +0.90 mm` anti-bind margin above `Ls`).

| Module / Class | Role & Print Orientation |
|---|---|
| `cam_utils.py` | Shared spring & 3-lobe rounded-apex V-cam constants (`CAM_LOBES = 3`, `CAM_LIFT = 1.4 mm`, `alpha ~ 36.1°` at `r_m = 4.225 mm`), kinematic helpers, and exact zero-ripple ruled-BSpline V-cam cutters. |
| `shaft_crown.py` / `ShaftCrown` | Couples onto the servo spline (`servo_profile="SG90"` / `"SPMSA370"` press-fit, or `"INJS2065"` 25T fluted socket with M3 flathead screw retention). Prints spline-face down (`Z = 0`), 3-lobe cam UP, `R = 3.30 mm` centering pilot with 45° lead-in nose (`+0.60 mm` total engagement at max lift), 45° internal socket-to-screw cone, and `0.40 mm × 45°` B1 bed chamfers. For `"INJS2065"` (25T `Ø 5.93 mm` hardened steel spline + M3 center thread), auto-selects a print-calibrated 25-flute spline socket (`spline_teeth = 25`, `spline_tooth_depth = 0.24 mm`, `spline_bore_r = 3.00 + profile.slip.radial`, or smooth `2.95 + profile.press.radial` with `spline_teeth = 0`), `disc_height = 5.40 mm`, `inner_disk_height = 7.20 mm`, `pilot_nose_chamfer = 0.20 mm` (`pilot_top_z = 7.40 mm`), `spline_socket_depth = 3.20 mm` (so the 45° internal cone stops on the spline tip strictly above both 7 kg and PRO servo cases), profile-cleared M3 through-bore (`shaft_bore_r = 1.50 + profile.free.radial`), and `screw_countersink_r = 2.65 mm` (90° flathead seat for a DIN 7991 / ISO 7046 `M3 × 8` flathead retaining screw clearing `ShaftBody` across all profiles; do not use `M3 × 10`) so unmodified `ShaftBody` and `SpringSeatWasher` drop right in. |
| `shaft_body.py` / `ShaftBody` | Driven 3-lobe cam + Lego Technic cross-axle output (`profile`-resolved pilot bore and `TechnicAxleHole`). `.solid` ships flipped 180° print-ready (axle face on bed, 44° self-supporting flare, cam UP); `.assembled_solid()` returns upright assembly orientation (`Z_world = 10.30 -> 20.90 mm`). |
| `spring_seat_washer.py` / `SpringSeatWasher` | Converts `ShaftBody`'s 44° flare into a dead-flat horizontal spring seat at `Z_world = 14.40 mm`. Prints flat spring-seat face on bed (`Z = 0`, `1.40 mm` = 7 layers: `0.80 mm` base + `0.60 mm` 44° mating inner cone UP out to `R = 4.48 mm`; accepted M1 bevel-tip deviation: `0.47 mm > 1e` outer rim flat backed by the `1.05 mm` base ring). |
| `shaft_with_saver.py` / `ServoSaverKit` | Re-exports `ShaftCrown`, `ShaftBody`, `SpringSeatWasher`; defines the unified first-class `ServoSaverKit` assembly (`PartProtocol` + `AssemblyProtocol` + `ManufacturingIntentProtocol`) combining the matched 2-piece mount (`Base` + `Clamp`), 3-piece servo saver, and optional `hardware_clearance` reference servo (`to_assembly()`, `to_print_assembly()`, `print_plate()`, `manufacturing_intent(print_oriented=False|True)`); and exposes `assemble()` (with `include_mount=True` appending both `Base` and `Clamp`) plus `build_print_plate()` for bed-ready multi-body plate + composed `ManufacturingIntent` export. |

Preview the full kit or assembled servo saver:

```bash
python3 vibe_cading/tools/render_3d.py vibe_cading.lego_adapters.servos.shaft_with_saver.ServoSaverKit --params servo_profile=INJS2065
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

- **Slip lockout (no spring):** To lock out cam slip without a compression
  spring, replace the spring and thin `1.40 mm` washer with a tall
  `SpringSeatWasher(height=7.00)` (or `height=7.10` for `0.10 mm` layer
  heights). Seated at `Z_world = 13.00 -> 20.00 mm` (`20.10 mm`), it fills the
  `7.20 mm` flare-to-ceiling span (`Z_world = 13.00 -> 20.20 mm`) inside
  `ServoMountBase` with `0.20 mm` (`0.10 mm`) axial running clearance (~`±3.7°`
  free cam play at `height=7.00`, ~`±1.9°` at `height=7.10` before hard stop
  against the ceiling) while keeping `ShaftCrown` separately serviceable before
  installing `ShaftBody`.

## Servo Housings (`sg90/` & `injs2065/`)

| File / Class | Description |
|---|---|
| `sg90/servo_mount.py` / `ServoMountBase`, `ServoMountClamp`, `ServoMountAssembly` | **Upgraded 2-piece, support-free, glue-free** SG90 / Spektrum A370 housing (`24 × 24 × 21.2 mm` base with `R = 4.0 mm` upper corners transitioning via a support-free `<= 43.5°` rear-corner bevel at `Z = 7.2 -> 5.4 mm` into a straight `5.4 mm` lower rear skirt + flat-printing `5.4 mm` clamp arm with a flush flat front mating face at `Y = 6.4 + slip.radial`, `R = 9.5 mm` curved rear tail, and 45° countersunk rear tab screw hole). Interlocks mechanically via symmetric 45° horizontal Y-dovetail slots/rails (`0.8 mm` vertical neck land + exact 45° bevel `Z = 0.8 -> 2.0 mm`, full-length `>= 1.35 mm` outer slot walls all the way to `Y = 6.4 mm` meeting Clamp across a hairline `slip.radial` seam, `0.4 mm × 45°` tip lead-in chamfers, and `0.20 mm` B1 rail bed-edge relief) with compliant 45° tactile snap-detent bumps/recesses (`0.000 mm³` seated interference, positive `±Z` spring-thrust lock and `+Y` detent click, zero glue, zero legacy `Z = 6.0` cantilevers). `ServoMountBase` uses `TechnicPinHole(..., counterbore_ends="both", counterbore_chamfer="far")` on the 4 top blind pin holes (keeping both counterbores intact with zero OH5 ceilings) and plain round `TechnicPinHole(..., counterbore_ends="entry")` on the 4 horizontal side holes (keeping `>= 1.10 mm` solid dovetail roof), achieving **zero planar C1 overhangs** and **`0` C2 ceiling failures** on both `ServoMountBase.print_solid()` and `ServoMountClamp.solid` across `fdm_standard` and `petg`. Accepts `profile: ProfileSpec = None` across all three classes (`resolve_profile` forwarded to all LEGO Technic pin/axle bores and dovetail/mating clearances), keeps `ServoMountBase.solid` upright for backward compatibility while exposing bed-ready upside-down `ServoMountBase.print_solid()` and spaced bed-ready `ServoMountAssembly.print_plate()`. |
| `injs2065/servo_mount.py` / `Injs2065ServoMountBase`, `Injs2065ServoMountClamp`, `Injs2065ServoMountAssembly` | **2-piece, support-free, glue-free** INJORA INJS2065 (7 kg & PRO 9 kg) housing (`24 × 24 × 23.2 mm`, `+2.0 mm` taller than SG90 while preserving the exact `12.0 mm` = 1.5-stud side-to-top LEGO grid and all 12 Technic holes: 4 top corner dual-CB `counterbore_chamfer="far"` pin holes + 4 top axle holes at `Z = 15.2 -> 23.2 mm`, 4 horizontal side pin holes at `Z = 11.2 mm`). Features a `13.7 × 6.60 mm` open-bottom servo cavity clearing both 7 kg (`6.30 mm`) and PRO (`6.35 mm`) upper cases, `Z = 22.20 mm` spring ceiling (`1.00 mm` roof, `R = 3.75 mm` shaft exit bore), outboard-shifted 45° horizontal Y-dovetails (`X_in = 8.05`, `X_neck = 9.45`, `X_wide = 10.65`, `5.8 mm` tall rails with `>= 1.90 mm` solid roof below side pin counterbores) + tactile snap-detents, straight `6.6 mm` lower rear skirt + `<= 43.5°` corner bevel, `R = 9.5 mm` curved rear tail (`Y_max = 17.4 mm`) enclosing both 7 kg and PRO rear mounting ears, and profile-compensated M2 self-tapping pilot bores (`ClearanceHole` on nominal `Ø 1.60 mm` M2 tap + `profile.free.radial`, shifted `0.20 mm` outward along the open U-slots to `Y = -13.6` blind in Base and `Y = +13.8` through in Clamp, `27.4 mm` pitch; `>= 0.95 / 1.00 mm` cavity walls passing C3 across `fdm_standard` and `petg`). Pairs directly with `ShaftCrown(servo_profile="INJS2065")` and unmodified `ShaftBody` + `SpringSeatWasher` (`shaft_with_saver.assemble(servo_profile="INJS2065", include_mount=True, include_servo=True)`). |

`ServoMountBase` keeps the `21.2 mm` total height, side-wall (`Y = 2.4, -13.6`, `Z = 9.2`, 1 stud deep with outer counterbore only) and top-face 8 mm LEGO Technic pin/axle holes (top holes `Z = 13.2 -> 21.2 mm`), and the updated internal shaft pocket (`Z = 20.20 mm` spring ceiling -> `1.00 mm` / 5-layer roof, `R = 3.75 mm` top exit bore clearing the `R = 3.60 mm` `ShaftBody` barrel). It also opens the rear secondary-gearbox zone (`Z = 4.5 -> 8.7 mm`) into a hollow `8.4 × 10.8 mm` corridor (`X ∈ [-4.2, +4.2]`, `Y ∈ [-5.6, +5.2]`) so 9g metal-gear servos (Spektrum A370, MG90S, etc.) seat freely without trimming while retaining full `7.8 mm` side LEGO pin sleeves and a solid `1.2 mm` rear wall.

## Manufacturing Intent & Bed-Ready Print Plate Export

Every servo-saver and servo-mount class (`ShaftCrown`, `ShaftBody`, `SpringSeatWasher`, `ServoSaverKit`, `ServoMountBase`/`Clamp`/`Assembly`, and `Injs2065ServoMountBase`/`Clamp`/`Assembly`) implements `ManufacturingIntentProtocol` (`manufacturing_intent()`), so `vibe_cading/tools/export.py --format 3mf --embed-step` automatically embeds validated PETG slicing metadata, dynamic feature selectors, and orientation rules into `Metadata/manufacturing_intent.json`:

- **Servo saver (`ShaftCrown`, `ShaftBody`, `SpringSeatWasher`):** declares `0.10 mm` target layer height (`0.12 mm` max), `4`-wall / `100%` infill floors, `allow_auto_reorient=False`, `fine_layers=0.10` (`strength="must"`) on the 3-lobe cam ramps/valleys and 44° cones, dynamic Z bounds matching `servo_profile` and washer `height`, and PETG / `x-petg-slicing` hints (`scarf_seam="forbid"`, `wall_generator="arachne"`, `wall_order="inner_outer"`, `avoid_crossing_walls=True`).
- **Servo mounts (`sg90/` & `injs2065/`):** clamps declare bed-ready `0.20 mm` (`0.10–0.20 mm`) slicing hints; bases support `manufacturing_intent(print_oriented=False)` (default matching upright `.solid`, instructing slicers via `up_axis=(0, 0, -1)` to flip the flat top LEGO face onto the bed) and `manufacturing_intent(print_oriented=True)` (matching `.print_solid()` with `up_axis=(0, 0, 1)`, `allow_auto_reorient=False`); mount assemblies (`ServoMountAssembly` and `Injs2065ServoMountAssembly`, strictly 2-piece `Base` + `Clamp` housings) declare an upright reference pose (`up_axis=(0, 0, 1)`, `strength="avoid"`, omitting `supports.policy="none"` so unsplit upright exports never falsely claim support-free printing) when `print_oriented=False`, and bed-ready support-free `print_plate()` metadata (`up_axis=(0, 0, 1)`, `strength="must"`, `allow_auto_reorient=False`, `supports.policy="none"`) when `print_oriented=True`.
- **Full kit (`ServoSaverKit`):** combines the matched 2-piece mount (`Base` + `Clamp`), 3-piece servo saver (`ShaftCrown`, `ShaftBody`, `SpringSeatWasher`), and optional `hardware_clearance` reference servo (`include_servo=True`) for `"SG90"`, `"SPMSA370"`, or `"INJS2065"`. `manufacturing_intent(print_oriented=False)` emits the upright reference intent (`strength="avoid"`, `allow_auto_reorient=True`, `supports=None`, translated upright selectors, and `cooling_note` pointing to `print_plate()` / `build_print_plate()`), while `manufacturing_intent(print_oriented=True)` delegates to `build_print_plate()` (preserving `x-plate-plan`, `BodySelector` `ReinforcedRegion`s, and `allow_auto_reorient=False`).

Use `ServoSaverKit(...).to_print_assembly()` / `.print_plate()` or `shaft_with_saver.build_print_plate()` to build a zero-overlap bed-ready kit `Assembly` paired with a composed `ManufacturingIntent` (translated component selectors, propagated `elephant_foot_relief_modeled` with per-body detail, `BodySelector` 100%-solid `ReinforcedRegion`s on every fine-layer body, and `x-plate-plan` splitting Plate 1 mount at `0.20 mm` and Plate 2 saver + washers at `0.10 mm` / `0.12 mm` fallback). The default `washer_heights=(1.4, 2.0, 2.6)` includes the nominal `1.4 mm` full-travel washer (`4.40 mm` compressed gap at `1.40 mm` lift for `Ls <= 4.05 mm` springs) plus taller `2.0 mm` (`3.80 mm` gap) and `2.6 mm` (`3.20 mm` gap) preload-tuning shims for stiffer break-away / reduced travel or shorter solid-height springs:

```python
from vibe_cading.lego_adapters.servos.shaft_with_saver import ServoSaverKit, build_print_plate

kit = ServoSaverKit(servo_profile="INJS2065", profile="petg")  # or "SG90" / "SPMSA370"
plate_asm = kit.to_print_assembly()
plate_intent = kit.manufacturing_intent(print_oriented=True)
plate_asm.export_3mf("tmp/exports/injs2065_kit.3mf", embed_step=True, intent=plate_intent)

# Or directly via build_print_plate():
asm, intent = build_print_plate(
    servo_profile="INJS2065",
    profile="petg",
    washer_heights=(1.4, 2.0, 2.6),
    include_lockout=False,
    include_mount=True,
)
```
