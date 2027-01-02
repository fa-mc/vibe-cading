# 540/550 RC Motor LEGO Control+ XL Adapters

Parametric 2-piece strict LEGO Control+ XL housing, captive ``Ø3.175 mm``
D-shaft drivetrain couplers, and swappable Module 1.0 hex-bore spur gears
connecting standard 540/550 brushed RC motors to the LEGO Technic **8 mm stud
grid** with zero external screw ears.

## Target Hardware (Primary-Source Measurements)

Measured on an Injora 540 5-slot 14T brushed RC motor (standard 540/550
mounting bolt circle):

- **Centering crown boss:** ``Ø13.0 × 3.7 mm``
- **Faceplate mounting screws:** ``2× M3`` on ``25.0 mm`` PCD (45° diagonal
  ``(±8.839, ±8.839) mm``), using ISO 10642 ``M3 × 10`` flat-head screws
- **Motor shaft:** ``Ø3.175 mm`` (``1/8"``), ``13.0 mm`` total protrusion
  above crown (``3.2 mm`` round root + ``9.8 mm`` D-cut ``2.75 mm`` across flat)

## Package Contents

| Module / Class | Responsibility & Print Orientation |
|---|---|
| `motor_540_mount.py` / `Motor540RearPlate` | **Layer 2 (`Z = 0..8.0 mm`):** strict `3×5` studs (`39.8 × 23.8 × 8.0 mm`), 6 horizontal side `TechnicPinHole`s (`depth=8.0`, `counterbore_ends="both"`), `Ø13.0 × 3.7 mm` crown pilot + 45° step + `Ø14.0 mm` coupler cavity, 2× M3 90° flat-head countersinks (`Ø6.40 mm` opening recessed `0.70 mm` below `Z = 8.0`), and 2× straight drop-in press-fit pin sockets at `(-8.0, +8.0)` / `(+8.0, -8.0)` (`Ø4.80 + 2*press.radial`, `5.3 mm` deep, `0.4 mm` entry chamfer). Prints flat on `Z = 0`. |
| `motor_540_mount.py` / `Motor540FrontNose` | **Layer 1 (`Z_asm = 8.0..16.0 mm`):** strict `3×3` studs (`23.8 × 23.8 × 8.0 mm`), 4 front Control+ XL pin holes (`counterbore_diameter=6.0`, `counterbore_depth=0.8`, `counterbore_chamfer="far"`), 4 side pin holes (`X = ±11.9, Y = ±8.0`), `Ø8.8 mm` center coupler bore, and 2× integral `Ø4.80 × 5.0 mm` straight press-fit alignment pins (`0.5 mm` tip chamfer, `0.35 mm` root flare). `.solid` is upright (`Z = 3..16`); `.print_solid()` flips 180° onto its flat front face (`Z = 0`, pins pointing `+Z`). |
| `motor_540_mount.py` / `Motor540MountAssembly` | Strictly 2-piece Control+ XL housing (`Motor540RearPlate` + `Motor540FrontNose`) implementing `PartProtocol`, `AssemblyProtocol`, and `ManufacturingIntentProtocol`, plus bed-ready `.to_print_assembly()` / `.print_plate()`. |
| `motor_540_couplers.py` / `Motor540AxleCoupler` | Captive female LEGO Technic cross-axle socket coupler (`Z_asm = 3.85..23.9 mm`, `7.9 mm` above Layer 1, `Ø7.6 mm` barrel, `7.0 mm` `TechnicAxleHole` socket, stepped `free`-fit round → 43°-beveled D-cut bore, flush radial `M3 × 2.5 mm` self-tapping grub screw onto D-flat at `Z_asm = 11.5 mm`). Prints upright on `Z = 0`, 100% solid. |
| `motor_540_couplers.py` / `Motor540HexCoupler` | Captive `6.0 mm` across-flats hex output shaft (`6.93 mm` across corners `< Ø8.8 mm` nose bore so `Motor540FrontNose` drops cleanly over it AFTER tightening the flush radial `M3 × 2.5` grub screw), integral `0.25 mm` `Ø7.4 mm` axial gear thrust shoulder at `Z_asm = 16.25 mm` holding gears off the stationary nose face, `7.65 mm` exposed hex (`Z_asm = 16.25..23.9 mm`), 45° conical shaft-bore roof, optional `M3` blind end-retainer tap (`4.4 mm` deep). Prints upright on `Z = 0`, 100% solid. |
| `mod1_hex_gear.py` / `Mod1HexGear` | Parametric Module 1.0 (`20°` PA, `7.4 mm` face width) LEGO-compatible spur gear with slip-fit `6.0 mm` hex bore (`+2 * slip.radial`), enforcing `root_r - bore_r >= 1.0 mm`. Validated `12T` (meshes with LEGO 20T at 2 studs / 36T at 3 studs) and `16T` (meshes with LEGO 16T at 2 studs / 24T at 2.5 studs); unshifted defaults intentionally emit `SpurGear`'s undercut advisory `UserWarning` to preserve exact LEGO 8 mm grid center distances. Prints flat on `Z = 0`, 100% solid. |
| `motor_540_kit.py` / `Motor540MountKit` | Unified first-class kit (`PartProtocol` + `AssemblyProtocol` + `ManufacturingIntentProtocol`) with `.to_assembly()`, `.to_print_assembly()`, `.print_plate()`, `.manufacturing_intent(print_oriented=False\|True)`, plus module-level `assemble()` and `build_print_plate()`. |

## Assembly Sequence

1. Bolt `Motor540RearPlate` to the 540/550 motor faceplate with two ISO 10642 `M3 × 10` flat-head screws (heads sit recessed `0.70 mm` below the `Z = 8.0` seam).
2. Slide `Motor540HexCoupler` (or `Motor540AxleCoupler`) onto the `Ø3.175 mm` D-shaft with a `0.15 mm` feeler/paper shim on the `3.7 mm` motor crown so the hub sits at `Z_asm = 3.85 mm` (`0.15 mm` clear of both the stationary crown and Layer 1; verify motor shaft axial end-play stays `< 0.15 mm`), then tighten a flush radial `M3 × 2.5 mm` grub screw onto the D-flat while the neck is fully exposed (sits flush inside the `Ø7.4 mm` neck with `0.44 mm` nominal / `0.30 mm` worst-case `petg` shift clearance to the `Ø8.8 mm` nose bore; avoid `M3 × 3 mm` whose corners reach `R = 4.425 mm`).
3. Press `Motor540FrontNose` straight down along `-Z` over the coupler shaft until the dual `Ø4.80 mm` press-fit alignment pins seat flush into `Motor540RearPlate`.
4. Slide the chosen `Mod1HexGear` (`12T`, `16T`, or custom tooth count) onto the protruding `6.0 mm` hex shaft until it stops against the integral `Ø7.4 mm` thrust shoulder at `Z_asm = 16.25 mm` (keeping the gear clear of the stationary front nose), and optionally retain with an `M3` end screw and washer.
5. **Frame mounting note:** when running `Mod1HexGear` pinions (`12T` OD `14 mm`, `16T` OD `18 mm`), mount the motor to your Technic chassis via the **10 side pin holes** (6 on `Motor540RearPlate` + 4 on `Motor540FrontNose`); beams attached flush to the 4 front pin holes `(±8, 0), (0, ±8)` intersect the gear envelope (the 4 front holes remain fully usable with `Motor540AxleCoupler`).

## Documented Accepted DfAM & Structural Deviations

- **Strict 3-stud M3 countersink top scallop & side-CB membrane (`Motor540RearPlate`):** the standard `25.0 mm` 540 bolt circle puts screw centers `3.06 mm` from the strict `23.8 mm` 3-stud edge (`Y = ±11.9 mm`), so the `Ø6.40 mm` flat-head mouth opens `0.14 mm` over the top `0.70 mm` recess and leaves a `0.18–0.23 mm` membrane to the adjacent inner side-pin counterbore near `(±11.95, ±8.84, 7.0–7.2)` while retaining `>= 1.26 mm` solid wall around the shank below.
- **Horizontal circular Technic pin holes & bore-to-CB wall (`Motor540RearPlate`, `Motor540FrontNose`):** all horizontal side Technic pin holes stay standard round (`OH3`) for authentic LEGO pin engagement; on the `3×3` nose, the `Ø6.2 mm` side-pin counterbores also graze the `R = 1.5 mm` corner fillets, and the `Ø8.8 mm` center coupler bore leaves a `0.60 mm` annular wall to each front `Ø6.0 mm` counterbore (at `X/Y = ±4.40..5.00 mm`, inherited from the strict 3×3 Control+ XL grid).
- **Radial grub-screw bore & automated `structural_check` notes (`Motor540RearPlate`, `Motor540FrontNose`, `Motor540AxleCoupler`, `Motor540HexCoupler`):** the small horizontal circular M3 tap hole (`OH3`) intersecting the `Ø7.4 mm` cylindrical neck creates expected C3 tangent-lip hits; on tight profiles (`fdm_standard`), `Motor540AxleCoupler`'s `+0.10 mm` shaft-bore boolean overcut leaves four `~0.03 mm²` inner-valley corners under the cross-axle fillets (`0.00 mm²` on `petg`). Automated `structural_check` flags `SC1`/`SC2`/`SC4` on the compact LEGO-grid counterbore walls/margins of both housing pieces and `SC5` interlayer torsion on upright Z-printed couplers; these are accepted trade-offs of the strict 3×5 / 3×3 Control+ XL envelope and are mitigated by 4-wall PETG housings and 100%-solid (`>= 6` concentric wall loops) couplers clamped directly onto the steel motor D-flat across the torque zone.
- **Press-fit pins & self-tapping M3 pilots (`dfam-fdm:F4,H3`):** calibrate `press.radial` on your target printer/PETG spool (or print a quick pin/pilot fit coupon) before final assembly so both the `Ø4.80 mm` press-fit nose alignment pins (axial retention relies on calibrated `press` friction) and the self-tapping `M3 × 2.5` radial grub / `M3` axial retainer pilots engage cleanly without slipping or splitting.
- **`Mod1HexGear` (`12T` & `16T`):** passes all `C1`–`C5` checks (`0.0 mm²` overhangs, zero C2 ceilings, `>= 1.11 mm` C3 min wall) across `fdm_standard` and `petg`.

## Preview & Bed-Ready 3MF Export

```bash
python3 vibe_cading/tools/render_3d.py vibe_cading.lego_adapters.motors.motor_540_kit.Motor540MountKit
python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.lego_adapters.motors.motor_540_kit --explode Z=8
```

```python
from vibe_cading.lego_adapters.motors import Motor540MountKit, build_print_plate

kit = Motor540MountKit(coupler_type="hex6", profile="petg")
plate_asm = kit.to_print_assembly()
plate_intent = kit.manufacturing_intent(print_oriented=True)
plate_asm.export_3mf("tmp/motor_540_kit.3mf", embed_step=True, intent=plate_intent)

# Or build a drivetrain-only reprint plate (hex6 coupler + 12T & 16T gears):
drivetrain_asm, drivetrain_intent = build_print_plate(
    profile="petg",
    include_housing=False,
    include_female_coupler=False,
    gear_teeth=(12, 16),
)
```

See also [docs/manufacturing-intent.md](../../../docs/manufacturing-intent.md) and [vibe_cading/lego_adapters/servos/README.md](../servos/README.md).
