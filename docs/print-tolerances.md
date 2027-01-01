# Print Tolerances Reference

This document is the single reference for the project's print-tolerance taxonomy: the required `process` field (`fdm` / `sla` / `sls` / `cnc` / `other`) plus the `FitGrade` × `{free, slip, press}` × `{radial, axial, slot}` matrix that every model class reads through [`resolve_profile()`](../vibe_cading/print_settings.py#L858) / [`get_profile()`](../vibe_cading/print_settings.py#L795). It covers both *what each knob means* (and which models read it) and the *calibration workflow* (§4) for tuning each knob against a printed gauge.

All allowances are in millimeters. All values are read live from [`vibe_cading/print_settings.py`](../vibe_cading/print_settings.py) and pinned in [`tests/test_tolerance_profile.py`](../tests/test_tolerance_profile.py) T9b.

---

## 1. The Three Fit Grades: `free` / `slip` / `press`

The project models a hardware fit as one of three physical archetypes. Picking the right grade is the first decision a consumer makes; the numeric allowance is then resolved per machine via the active profile.

| Grade   | Physical semantics                                                                                                | `fdm_standard.radial` (mm) | Canonical example                                                                  |
|---------|-------------------------------------------------------------------------------------------------------------------|----------------------------|------------------------------------------------------------------------------------|
| `free`  | Loose, no-binding, passes straight through. The hole wall is *not* a working surface — the screw/peg floats.       | `0.15`                     | M3 clearance hole for a machine screw passing through a plate.                     |
| `slip`  | Snug; slides with mild friction. The hole walls *are* the contact surface — bearing seats, Lego axle sockets.      | `0.05`                     | Bearing inner-race shaft, Lego Technic cross axle slot.                            |
| `press` | Interference fit. The peg is **larger** than the nominal hole envelope so it must be hammered or firmly pressed in. | `0.04`                     | Bearing outer-race pocket, M3 hex-nut press-pocket (`MetricHexNut.to_cutter(fit="press")`). |

### Why the shipped values look the way they do

Read [`_FALLBACK_PROFILES["fdm_standard"]`](../vibe_cading/print_settings.py#L540) for the source-of-truth values:

- **`free` is three times looser than `slip`** (`0.15` vs `0.05`). A screw shank passing through a hole has all the headroom it wants — the walls are not load-bearing — so we err generously. A slip-fit bearing seat is dimensionally meaningful — the wall *is* the contact surface — so we err tight.
- **`press` is the tightest** (`0.04`). A press joint relies on interference; *adding* radial clearance defeats it. The shipped value is calibrated assuming a typical FDM `0.4 mm` nozzle's hole-shrink behavior, so the printed hole still binds. On a printer that prints holes oversize you may need `press.radial` slightly negative — calibrate with [`vibe_cading/tools/calibrate.py`](../vibe_cading/tools/calibrate.py).

### Worked example (one consumer per grade)

| Grade   | Consumer call site                                       | Formula                                                       | M3 nominal | Printed diameter (`fdm_standard`) |
|---------|----------------------------------------------------------|---------------------------------------------------------------|------------|------------------------------------|
| `free`  | [`ClearanceHole.to_cutter`](../vibe_cading/mechanical/holes.py#L67) | `r = D/2 + profile.free.radial`                               | D = 3.2 mm | 3.20 + 2·0.15 = **3.50 mm**        |
| `slip`  | [`Bearing.shaft_cutter`](../vibe_cading/mechanical/bearings/bearing.py#L154) | `r = D_inner/2 + profile.slip.radial`                         | D = 5.0 mm | 5.00 + 2·0.05 = **5.10 mm**        |
| `slip`  | [`TechnicPinHole.standard`](../vibe_cading/lego/cutters/technic_pin_hole.py) (default) | `bore = PIN_HOLE_DIAMETER + 2 * profile.slip.radial`         | D = 4.8 mm | 4.80 + 2·0.05 = **4.90 mm**        |
| `press` | [`Bearing.outer_pocket`](../vibe_cading/mechanical/bearings/bearing.py#L83) (default `fit=`) | `r = D_outer/2 + profile.press.radial`                        | D = 10.0 mm | 10.00 + 2·0.04 = **10.08 mm**     |

(`+0.04` on a press pocket sounds like it *loosens* the joint — it does, by exactly enough that an OD-`10.00 mm` bearing presses into a `10.08 mm` printed hole rather than failing to insert at all. Recalibrate against your own printer with [`vibe_cading/tools/calibrate.py`](../vibe_cading/tools/calibrate.py).)

---

## 2. The Three Allowances: `radial` / `axial` / `slot`

Each `FitGrade` carries three orthogonal numeric fields (see [`FitGrade`](../vibe_cading/print_settings.py#L185-L204)). They are independent because they map to physically distinct FDM failure modes — radial can't compensate for layer-line sag, and slot can't compensate for round-feature shrink. A consumer reads only the fields its geometry needs.

### 2.1 `radial` — half-extra-material on diameter

**What it modifies:** cross-section diameter of any round, polygonal, or width-defined feature. Half-extra-material per side: a `+0.15 mm` radial widens a hole's diameter by `0.30 mm` (or, equivalently, a shaft's diameter by `0.30 mm` when negative).

**Why it's a separate knob:** radial captures the dominant FDM error mode — wall-thickness shrink from extrusion-width overshoot on the perimeter pass. It's the knob most users actually calibrate.

**Shipped `fdm_standard` values:** `free=0.15`, `slip=0.05`, `press=0.04`.

**Consumers (sample — every `.to_cutter()` in the library reads this field):**

| Consumer                                                                                       | Grade   | Reference                                                                                        |
|------------------------------------------------------------------------------------------------|---------|--------------------------------------------------------------------------------------------------|
| `ClearanceHole.to_cutter`                                                                      | `free`  | [`holes.py:67`](../vibe_cading/mechanical/holes.py#L67)                                          |
| `CounterboreHole.to_cutter` (shaft + head)                                                     | `free`  | [`holes.py:146`](../vibe_cading/mechanical/holes.py#L146)                                        |
| `TeardropHole.to_cutter`                                                                       | `free`  | [`holes.py:233`](../vibe_cading/mechanical/holes.py#L233)                                        |
| `SlottedHole.to_cutter`                                                                        | `free`  | [`holes.py:283`](../vibe_cading/mechanical/holes.py#L283)                                        |
| `CaptiveNutPocket.to_cutter`                                                                   | `free`  | [`holes.py:465`](../vibe_cading/mechanical/holes.py#L465)                                        |
| `TaperedHole.to_cutter` (top + bottom radii)                                                   | `free`  | [`holes.py:332`](../vibe_cading/mechanical/holes.py#L332)                                        |
| `Keyhole.to_cutter` (head + shaft)                                                             | `free`  | [`holes.py:407`](../vibe_cading/mechanical/holes.py#L407)                                        |
| `MetricMachineScrew.to_cutter` (delegates to `CounterboreHole`)                                | `free`  | [`screws/metric.py`](../vibe_cading/mechanical/screws/metric.py)                                 |
| `MetricHexNut.to_cutter(fit="captive")`                                                        | `free`  | [`nuts/metric.py`](../vibe_cading/mechanical/nuts/metric.py) (via `CaptiveNutPocket`)            |
| `MetricHexNut.to_cutter(fit="press")` (synthesises `prof.press` onto `effective.free`)         | `press` | [`nuts/metric.py`](../vibe_cading/mechanical/nuts/metric.py)                                     |
| `MetricSquareNut.to_cutter`                                                                    | `free`  | [`nuts/metric.py`](../vibe_cading/mechanical/nuts/metric.py)                                     |
| `TNut.to_cutter` (pocket + slot)                                                               | `free`  | [`nuts/tnut.py`](../vibe_cading/mechanical/nuts/tnut.py)                                         |
| `Bearing.outer_pocket` (chooses grade by `fit=` kwarg, default `"press"`)                      | `press`*| [`bearing.py:83`](../vibe_cading/mechanical/bearings/bearing.py#L83)                             |
| `Bearing.shaft_cutter`                                                                         | `slip`  | [`bearing.py:154`](../vibe_cading/mechanical/bearings/bearing.py#L154)                           |
| `DiscMagnet.to_cutter`                                                                         | `slip`  | [`magnets.py:36`](../vibe_cading/mechanical/magnets.py#L36)                                      |
| `BarMagnet.to_cutter`                                                                          | `slip`  | [`magnets.py:106`](../vibe_cading/mechanical/magnets.py#L106)                                    |
| `HexStandoff.to_cutter`                                                                        | `free`  | [`standoffs.py`](../vibe_cading/mechanical/standoffs.py)                                         |
| `CableClip` (cable saddle bore, ear teardrop bores, and `to_cutter()`)                         | `free`  | [`cable_clip.py:299`](../vibe_cading/mechanical/enclosures/cable_clip.py#L299)                   |
| `PrintInPlaceHinge` (clearance + face gap)                                                     | `free`  | [`hinge.py:69`](../vibe_cading/mechanical/hinge.py#L69)                                          |
| `TechnicAxleHole` (`TIP_TO_TIP` cross envelope; chooses grade by `fit=` kwarg)                 | `slip`* | [`technic_axle_hole.py`](../vibe_cading/lego/cutters/technic_axle_hole.py)                       |
| `TechnicPinHole.standard` (round pin socket bore; chooses grade by `fit=` kwarg; counterbore stays at nominal) | `slip`* | [`technic_pin_hole.py`](../vibe_cading/lego/cutters/technic_pin_hole.py)                         |
| `FreespinHexHub` (deprecated; blind bearing pocket lateral inflation via `Bearing.blind_pocket_dims`) | `free`  | [`bearing.py:118`](../vibe_cading/mechanical/bearings/bearing.py#L118)                           |
| `HexHubNut` (hex-side blind bearing pocket via `Bearing.blind_pocket_dims`; chooses grade by `bearing_fit=` kwarg, default `"press"`) | `press`*| [`hex_hub_nut.py`](../vibe_cading/rc/hex_hub_bearing/hex_hub_nut.py)                             |
| `BearingHexHousing` (shaft-side bearing pocket, calls `Bearing.outer_pocket(fit=self.bearing_fit)`, default `"press"`) | `press`*| [`bearing_hex_housing.py`](../vibe_cading/rc/hex_hub_bearing/bearing_hex_housing.py)              |
| `PillowBlockMount` (bearing pocket via `Bearing.outer_pocket(fit="press")`, mounting slots/holes via `SlottedHole`/`ClearanceHole`) | `press` / `free` | [`pillow_block.py`](../vibe_cading/mechanical/bearings/pillow_block.py) |
| `StepperMotorMount` (NEMA pilot, motor holes/slots, and base/frame holes via `ClearanceHole`/`SlottedHole`) | `free` | [`stepper_motor_mount.py`](../vibe_cading/mechanical/mounts/stepper_motor_mount.py) |
| `ShaftCoupler` (shaft bores via `slip.radial`; M3 captive-nut traps and radial set-screw bores via `CaptiveNutPocket`/`ClearanceHole`) | `slip` / `free` | [`couplers.py`](../vibe_cading/mechanical/couplers.py) |
| `DeviceStand` (device cradle pocket depth `device_thickness_mm + 2 * free.radial`, foldable `PrintInPlaceHinge` and side gaps) | `free` | [`device_stand.py`](../vibe_cading/mechanical/mounts/device_stand.py) |
| `ThreadedContainer` (45° FDM trapezoidal internal lid thread radial shift via `ScrewThread.to_cutter(..., include_axial=True)`) | `free` | [`threaded_container.py`](../vibe_cading/mechanical/enclosures/threaded_container.py) |
| `DeskClampHook` (45° FDM trapezoidal lower-jaw threaded bore radial shift via `ScrewThread.to_cutter(..., include_axial=True)`) | `free` | [`desk_clamp_hook.py`](../vibe_cading/mechanical/mounts/desk_clamp_hook.py) |

\* `TechnicAxleHole` and `TechnicPinHole` both default to `slip` but accept `fit="free"` / `fit="press"`; the grade selection happens at construction. `Bearing.outer_pocket` similarly defaults to `press` and accepts `fit="free"` / `fit="slip"`, and `HexHubNut` / `BearingHexHousing` / `HexHubWithBearing` default to `bearing_fit="press"` while accepting `"free"` or `"slip"`.

### 2.2 `axial` — extra material along the cut axis (typically Z)

**What it modifies:** depth of a counterbore, pocket, or recess along the cut axis. A `+0.20 mm` axial on a counterbore extends the head recess `0.20 mm` deeper so the head sits flush rather than proud.

**Why it's a separate knob:** radial alone can't compensate for layer-line sag. On an FDM printer the *bottom* of a downward-facing pocket sags slightly into the support, leaving the pocket shallower than designed. The fix is geometric (deepen the pocket), not radial. The two failure modes are independent — a printer that bores holes spot-on radially can still sag pockets axially.

**Shipped `fdm_standard` values:** `free=0.20`, `slip=0.20`, `press=0.20` (uniform across grades — the failure mode is layer-line behavior, not fit-grade).

**Consumers:**

| Consumer                                                                                       | Grade   | Reference                                                                                        |
|------------------------------------------------------------------------------------------------|---------|--------------------------------------------------------------------------------------------------|
| `CounterboreHole.to_cutter` (head recess depth: `z_recess = -tol.free.axial`)                  | `free`  | [`holes.py:146`](../vibe_cading/mechanical/holes.py#L146)                                        |
| `MetricMachineScrew.to_cutter` (head recess; delegates to `CounterboreHole`)                   | `free`  | [`screws/metric.py`](../vibe_cading/mechanical/screws/metric.py)                                 |
| `MetricHexNut.to_cutter` (pocket depth inflation)                                              | `free`  | [`nuts/metric.py`](../vibe_cading/mechanical/nuts/metric.py)                                     |
| `MetricSquareNut.to_cutter`                                                                    | `free`  | [`nuts/metric.py`](../vibe_cading/mechanical/nuts/metric.py)                                     |
| `TNut.to_cutter` (depth inflation per side)                                                    | `free`  | [`nuts/tnut.py`](../vibe_cading/mechanical/nuts/tnut.py)                                         |
| `Bearing.outer_pocket` (depth clearance; chooses grade by `fit=` kwarg, default `"press"`)     | `press`*| [`bearing.py:83`](../vibe_cading/mechanical/bearings/bearing.py#L83)                             |
| `DiscMagnet.to_cutter` (depth clearance)                                                       | `slip`  | [`magnets.py:36`](../vibe_cading/mechanical/magnets.py#L36)                                      |
| `BarMagnet.to_cutter` (Z clearance)                                                            | `slip`  | [`magnets.py:106`](../vibe_cading/mechanical/magnets.py#L106)                                    |
| `HexStandoff.to_cutter` (depth allowance)                                                      | `free`  | [`standoffs.py`](../vibe_cading/mechanical/standoffs.py)                                         |
| `FreespinHexHub` (deprecated; bearing pocket axial — `prof.free.axial + proud_margin`, `proud_margin=0.5` default via `Bearing.blind_pocket_dims`) | `free`  | [`bearing.py:118`](../vibe_cading/mechanical/bearings/bearing.py#L118)                           |
| `HexHubNut` (bearing pocket axial — `grade.axial + proud_margin` via `Bearing.blind_pocket_dims`; chooses grade by `bearing_fit=` kwarg, default `"press"`) | `press`*| [`hex_hub_nut.py`](../vibe_cading/rc/hex_hub_bearing/hex_hub_nut.py)                             |
| `BearingHexHousing` (depth clearance, calls `Bearing.outer_pocket(fit=self.bearing_fit)`, default `"press"`) | `press`*| [`bearing_hex_housing.py`](../vibe_cading/rc/hex_hub_bearing/bearing_hex_housing.py)              |
| `PillowBlockMount` (bearing pocket depth via `Bearing.outer_pocket(fit="press")`)              | `press` | [`pillow_block.py`](../vibe_cading/mechanical/bearings/pillow_block.py)                          |
| `ShaftCoupler` (captive M3 hex-nut pocket thickness via `free.axial`)                          | `free`  | [`couplers.py`](../vibe_cading/mechanical/couplers.py)                                           |
| `ThreadedContainer` (jar/lid shoulder & cap axial gap and trapezoidal thread axial play via `ScrewThread.to_cutter(..., include_axial=True)`) | `free` | [`threaded_container.py`](../vibe_cading/mechanical/enclosures/threaded_container.py) |
| `DeskClampHook` (lower-jaw trapezoidal thread axial play via `ScrewThread.to_cutter(..., include_axial=True)`) | `free` | [`desk_clamp_hook.py`](../vibe_cading/mechanical/mounts/desk_clamp_hook.py) |

Most through-hole consumers (`ClearanceHole`, `TeardropHole`, `CableClip.to_cutter`, etc.) do *not* read `axial` — they bake a fixed 100 mm overcut on both ends instead (see [`holes.py:29`](../vibe_cading/mechanical/holes.py#L29)).

### 2.3 `slot` — extra half-width applied **only** to narrow slots

**What it modifies:** an *additional* half-width on top of `radial`, applied **only** to narrow-slot widths (currently the arm width of a Lego Technic `+` cross axle hole).

**Why it's a separate knob:** a narrow `+` cross slot prints tighter on FDM than the round envelope of the same nominal — corner blowout from the perimeter tool path closes the slot more aggressively than it closes a circular hole. The two failure modes are physically distinct, so they need distinct knobs. See the [`FitGrade.slot` docstring](../vibe_cading/print_settings.py#L195-L204) for the rationale.

**Shipped `fdm_standard` values:** `free=0.0`, `slip=0.10`, `press=0.0`. Only the `slip.slot=0.10` is non-zero — the FDM conservative floor for slip-fit Lego axle holes. Resin and CNC profiles ship all-zero (no narrow-slot failure mode on those processes).

**Consumers (today: exactly one):**

| Consumer                                            | Field           | Reference                                                                            |
|-----------------------------------------------------|-----------------|--------------------------------------------------------------------------------------|
| `TechnicAxleHole.ARM_WIDTH` (the narrow `+` arms)   | `grade.slot`    | [`technic_axle_hole.py:143`](../vibe_cading/lego/cutters/technic_axle_hole.py#L143)  |

A new consumer that reads `slot` would be any cutter whose narrow-slot geometry experiences corner blowout — for example a future `TechnicAxleStub` or any custom narrow-`+` profile. Round-envelope features (everything else in the library today) leave `slot` at its `0.0` default and read only `radial` + `axial`.

---

## 3. Shipped Profile Reference & Required `process`

Every `ToleranceProfile` and profile JSON entry (`print_profiles.json`, `print_profiles_user.json`, and `--profile @file.json` snapshots) carries a **required `process` field** drawn from `PROCESS_TYPES` (`"fdm"`, `"sla"`, `"sls"`, `"cnc"`, or `"other"`). Downstream consumers such as `ManufacturingIntent`, `export.py`, `design_build.py`, and MCP `get_design_context` read `profile.process` directly rather than inferring it from profile names.

The eight shipped profiles in [`vibe_cading/print_profiles.json`](../vibe_cading/print_profiles.json) and [`_FALLBACK_PROFILES`](../vibe_cading/print_settings.py#L540-L611) resolve to the following required `process` values and 72 leaf-float grades when passed through [`_profile_from_nested`](../vibe_cading/print_settings.py#L250) (i.e. the per-field defaults in [`_fitgrade_from_dict`](../vibe_cading/print_settings.py#L233) fill any missing leaf with `0.0`). These tuples are pinned in [`tests/test_tolerance_profile.py`](../tests/test_tolerance_profile.py) T9b — `test_shipped_profiles_pinned_tuples` — and a regression in any value or JSON/fallback drift fails loudly.

| Profile          | `process` | `free.radial` | `free.axial` | `free.slot` | `slip.radial` | `slip.axial` | `slip.slot` | `press.radial` | `press.axial` | `press.slot` |
|------------------|-----------|---------------|--------------|-------------|---------------|--------------|-------------|----------------|---------------|--------------|
| `fdm_standard`   | `fdm`     | 0.15          | 0.20         | 0.0         | 0.05          | 0.20         | **0.10**    | 0.04           | 0.20          | 0.0          |
| `resin_precise`  | `sla`     | 0.05          | 0.05         | 0.0         | 0.03          | 0.05         | 0.0         | 0.02           | 0.05          | 0.0          |
| `cnc`            | `cnc`     | 0.02          | 0.0          | 0.0         | 0.01          | 0.0          | 0.0         | 0.0            | 0.0           | 0.0          |
| `petg`           | `fdm`     | 0.20          | 0.25         | 0.0         | 0.15          | 0.25         | **0.15**    | 0.06           | 0.25          | 0.0          |
| `pla`            | `fdm`     | 0.15          | 0.20         | 0.0         | 0.05          | 0.20         | **0.10**    | 0.04           | 0.20          | 0.0          |
| `tpu_95a`        | `fdm`     | 0.25          | 0.30         | 0.0         | 0.18          | 0.30         | **0.15**    | 0.00           | 0.30          | 0.0          |
| `tpu_72d`        | `fdm`     | 0.18          | 0.20         | 0.0         | 0.125         | 0.20         | **0.075**   | 0.04           | 0.20          | 0.0          |
| `abs_asa`        | `fdm`     | 0.20          | 0.25         | 0.0         | 0.10          | 0.25         | **0.12**    | 0.05           | 0.25          | 0.0          |

> **Calibration caveat — starting points, not per-machine truth.** The shipped FDM material-class profiles (`pla`, `petg`, `tpu_95a`, `tpu_72d`, `abs_asa`) are honest **material-class starting points**, **not** guaranteed per-machine calibrations for your printer (`tpu_72d` is seeded from a single-machine 72D calibration on `slip`/`press`/`axial`, with `free.radial` raised to `0.18` to preserve grade ordering). Real fit accuracy depends on your specific printer, nozzle wear, filament brand/moisture, and slicer flow settings. For repeatable precision fits, print [`ProfileCalibrationGauge`](../vibe_cading/mechanical/calibration/profile_calibration_gauge.py) and record a machine-specific `<machine>__<material>[__<brand>]` key in `local/print_profiles_user.json` using [`vibe_cading/tools/calibrate.py`](../vibe_cading/tools/calibrate.py) (§4). Per-machine profiles belong in user/community overrides rather than shipped engine defaults.

**How to read the table:**

- `fdm_standard` is the generic-FDM default baseline — conservative radials and axials, plus the narrow-slot floor on `slip.slot`. It is also the hardcoded fallback when no profile name is configured (see [`get_default_profile_name`](../vibe_cading/print_settings.py#L167)).
- `resin_precise` is ~3× tighter radially and ~4× tighter axially than `fdm_standard` — resin parts shrink uniformly and don't sag.
- `cnc` is ~10× tighter than `fdm_standard` and matches nominal directly (`press.radial=0.0`) — on a machined part the nominal IS the final dimension.
- `petg` is looser than `fdm_standard` on every radial and axial field and on `slip.slot` — PETG strings and oozes more than PLA on the same nozzle/temp, so a free/slip fit under-tolerances more readily if given PLA-grade clearances. `press.radial` gets a smaller absolute bump (+0.02 mm) than `free`/`slip` (+0.05 / +0.10 mm), since PETG's own flexibility already tolerates a snugger fit without cracking (unlike brittle PLA). Intended as the material starting point for parts documented as PETG-appropriate (e.g. heat-adjacent RC mounts), not a general FDM replacement for `fdm_standard`.
- `pla` is an explicit PLA material-class preset matching `fdm_standard` bit-for-bit, letting UIs and presets select `"pla"` explicitly without conflating material choice with the generic process fallback.
- `tpu_95a` targets elastomeric flexible TPU (Shore 85A–95A; see `material-selection` `MAT5`): soft, oozier extrusion and nozzle drag close small bores and pockets aggressively, so `free`, `slip`, `slip.slot`, and `axial` all widen substantially, while `press.radial=0.00` lets elastomer compliance grip nominal hardware directly without over-loosening.
- `tpu_72d` targets semi-rigid TPU (~Shore 72D; `MAT5`): seeded from a single-machine 72D calibration on `slip` (`radial=0.125`, `slot=0.075`), `press` (`radial=0.04`), and `axial` (`0.20`), with `free.radial` raised to `0.18` so all same-nominal library consumers (`TechnicPinHole`, `Bearing`, `PrintInPlaceHinge`) preserve strict `free >= slip >= press` radial monotonicity.
- `abs_asa` is an enclosed-chamber starting point for **small-to-medium bores** in ABS and ASA: slightly looser than PLA radially and axially to absorb reduced part-cooling fan speeds and local bore shrinkage. **Bulk large-span thermal shrinkage (~0.5–1.2% across long brackets/housings) belongs in your slicer's XY shrinkage compensation factor**, not in `ToleranceProfile` radial inflation (which is constant-mm, not proportional to part span).

---

## 4. Calibration: When to Tune vs Use Defaults

The project ships defaults forgiving enough that most users never tune — only the fussy fits earn a calibration cycle. The fewer the knobs a user must measure, the more reliably the system works out-of-the-box.

### Composable calibration gauges & helper

[`vibe_cading/mechanical/calibration/`](../vibe_cading/mechanical/calibration/) ships standalone, profile-independent gauge strips that [`ProfileCalibrationGauge`](../vibe_cading/mechanical/calibration/profile_calibration_gauge.py) fuses into a single monolithic `Z = 0` print:

| Gauge | What it calibrates | Nominal source |
|---|---|---|
| [`M3FitGauge`](../vibe_cading/mechanical/calibration/m3_fit_gauge.py) | `press.radial`, `slip.radial`, `free.radial` + `Z+` axial flush-seating check | M3 `major = 3.0 mm` (or `--shank-diameter`) for `press`/`slip`, `clearance = 3.2 mm` for `free`, `socket_head_h = 3.0 mm` |
| [`TechnicAxleFitGauge`](../vibe_cading/mechanical/calibration/technic_axle_fit_gauge.py) | Lego Technic `+` cross-slot (`slip.slot`, `S+` row at fixed `slot_slip_radial = 0.05 mm`) | `AXLE_HOLE_TIP_TO_TIP = 4.80 mm`, `AXLE_HOLE_ARM_WIDTH = 1.83 mm` |
| [`ProfileCalibrationGauge`](../vibe_cading/mechanical/calibration/profile_calibration_gauge.py) | Fuses any selection of gauges into one block — e.g. `gauges=("m3", "lego_axle")` or `gauges=[M3FitGauge(), TechnicAxleFitGauge()]` (default: M3-only) | Delegates to the composed strips |

[`vibe_cading/tools/calibrate.py`](../vibe_cading/tools/calibrate.py) back-solves radial allowances via `radial = (D − N) / 2` and atomically writes the measured values into `local/print_profiles_user.json` via field-level merge.

#### Quick start

1. Export a gauge to STEP/STL and print it flat on your machine:
   ```bash
   # Default M3 gauge
   python3 vibe_cading/tools/export.py \
       vibe_cading.mechanical.calibration.profile_calibration_gauge.ProfileCalibrationGauge \
       --out tmp/profile_gauge.step

   # Fused M3 + Lego Technic cross-axle gauge in one block
   python3 vibe_cading/tools/export.py \
       vibe_cading.mechanical.calibration.profile_calibration_gauge.ProfileCalibrationGauge \
       --params gauges=m3,lego_axle --out tmp/profile_gauge_full.step
   ```
2. Record your measured fits with `calibrate.py` (interactive or one-shot):
   ```bash
   python3 vibe_cading/tools/calibrate.py \
       --press-diameter 2.90 --slip-diameter 3.05 --free-diameter 3.30 \
       --slot 0.10 --process fdm --yes --profile bambu_p1s__tpu72d

   # Or update only the process tag on an existing / new SLA profile
   python3 vibe_cading/tools/calibrate.py \
       --process sla --yes --profile saturn4__tough_resin
   ```
3. Either set a global default `PRINT_PROFILE=<your_profile>` in `.env`, **or** pick a specific profile per build in `local/presets.toml`:
   ```toml
   [presets.my_tpu_spacer]
   model = "vibe_cading.rc.arrma_granite_wing_spacer.ArrmaGraniteWingSpacer"
   profile = "bambu_p1s__tpu72d"
   format = "stl"
   ```
   (`export.py` and MCP `compile_model(preset=...)` resolve precedence as **CLI `--profile` > preset `profile` > `PRINT_PROFILE` / `.env` > `fdm_standard`**.)

> **M3 gauge & `--process` notes:**
> - **Required `process` handling in `calibrate.py`:** Pass `--process {cnc,fdm,other,sla,sls}` standalone or alongside measurement flags to set a profile's process explicitly. When `--process` is omitted, `calibrate.py` preserves an existing entry's `"process"`, omits `"process"` on shipped-profile overrides (so they inherit from `print_profiles.json`), and defaults fresh custom profiles (or legacy custom entries missing `"process"`) to `"fdm"` so every written profile loads cleanly via `get_profile()`.
> - **Rolled M3 thread diameter:** Standard 6g M3 screw threads measure `2.874–2.980 mm` OD (under the `3.00 mm` nominal). Use the smooth unthreaded shoulder if available, or measure the tested shank with calipers and pass `--shank-diameter <mm>` so `press.radial` and `slip.radial` are not biased tight.
> - **Optional `slip.slot` & `axial`:** The `S+` cross-slot row uses a fixed universal baseline `slot_slip_radial = 0.05 mm`; if `--slot` is passed alongside a changed `slip.radial`, `calibrate.py` automatically compensates `slip.slot` by `r_built - r_new` (override `r_built` via `--slot-built-radial`) and warns that `TIP_TO_TIP` shifts (for critical Technic fits, verify with `TechnicAxleFitGauge(slot_slip_radial=<new slip.radial>)`). The `Z+` counterbore row verifies flush seating at the shipped `0.20 mm` axial allowance; pass `--axial <val>` only if you observe binding (warns if `< 0.20 mm`).

For Lego Technic axle-fit details, see [docs/lego-technic.md](lego-technic.md) → *Tuning Tolerances*.

---

## 5. User Override Patterns (the field-level merge contract)

User overrides in `print_profiles_user.json` recursively deep-merge onto the shipped defaults, **leaf-wins**. You override exactly the knob you measured; siblings inherit. See [`_deep_merge_profiles`](../vibe_cading/print_settings.py#L310) for the full semantics.

**File resolution order (first existing file wins — layers are not merged):**
0. `VIBE_IGNORE_USER_PROFILES=1` (or `ignore_user_profiles=True`) short-circuits steps 2–6 and loads only the shipped defaults (still honoring an explicit `VIBE_PRINT_PROFILES_USER_PATH`).
1. `VIBE_PRINT_PROFILES_USER_PATH` env var (explicit file path, if set and exists).
2. `VIBE_USER_CONFIG_DIR` env var — checks **only** `<dir>/print_profiles_user.json` and returns `None` if absent (short-circuits fallthrough for airtight test/CI isolation).
3. Current working directory: `./local/print_profiles_user.json`, then legacy `./print_profiles_user.json`.
4. Active checkout root: `<repo-root>/local/print_profiles_user.json`, then legacy `<repo-root>/print_profiles_user.json`.
5. Primary checkout root (when running inside a linked git worktree): `<primary-root>/local/print_profiles_user.json`, then legacy `<primary-root>/print_profiles_user.json`.
6. XDG fallback (wheel-only installs outside a checkout): `${XDG_CONFIG_HOME:-~/.config}/vibe-cading/print_profiles_user.json` (ignoring relative `XDG_CONFIG_HOME` per XDG spec).

Keeping your calibrated file at `<primary-root>/local/print_profiles_user.json` lets every linked git worktree and Docker bind-mount share one gitignored file without symlinks. `vibe_cading/tools/calibrate.py` updates the existing resolved file in place (honoring explicit `VIBE_PRINT_PROFILES_USER_PATH` or `VIBE_USER_CONFIG_DIR` even before creation), and defaults to `<primary-root>/local/print_profiles_user.json` when no user file exists yet (or the XDG path in a wheel-only install).

### Worked example: a fresh user-key entry

```jsonc
// local/print_profiles_user.json
{
  "bambu_p1s__pla_overture": {
    "process": "fdm",
    "slip": { "radial": 0.11 }
  }
}
```

Resolved `ToleranceProfile` for `bambu_p1s__pla_overture`:

| Field         | Resolved value | Source                                                                                  |
|---------------|----------------|------------------------------------------------------------------------------------------|
| `process`     | `"fdm"`        | Required user field (custom keys without a shipped parent raise `ValueError` if omitted). |
| `slip.radial` | `0.11`         | User override.                                                                           |
| `slip.axial`  | `0.0`          | **`_fitgrade_from_dict` safety default** — NOT the shipped `fdm_standard.slip.axial=0.20`. |
| `slip.slot`   | `0.0`          | **`_fitgrade_from_dict` safety default** — NOT the shipped `fdm_standard.slip.slot=0.10`. |

### Critical: field-level merge inherits from the **matched parent key**, not the `fdm_standard` floor

The deep-merge walks per-top-level-key. A fresh `bambu_p1s__pla_overture` entry has *no* shipped sibling to inherit from — the merge takes the user dict verbatim, so `"process"` MUST be declared on every custom user key (omitting `"process"` raises `ValueError`), and the per-field defaults in [`_fitgrade_from_dict`](../vibe_cading/print_settings.py#L233) (where `default_slot=0.0`) fill in any missing grade leaves. The shipped `fdm_standard.slip.slot=0.10` floor does **not** carry over.

This is the **surface-not-seed** contract the calibration helper warns about. If you want the FDM narrow-slot floor in your custom profile, you must restate it explicitly:

```jsonc
// local/print_profiles_user.json — explicit floor copy
{
  "bambu_p1s__pla_overture": {
    "process": "fdm",
    "slip": { "radial": 0.11, "slot": 0.10 }
  }
}
```

If you instead override **inside** a shipped key — `{"fdm_standard": {"slip": {"radial": 0.11}}}` — the deep-merge **does** inherit `"process"` and sibling grade fields from the shipped entry, because there's a matched parent dict to recurse into. See `test_deep_merge_leaf_wins` in [`tests/test_tolerance_profile.py:287`](../tests/test_tolerance_profile.py#L287) for the pinned dict assertion.

### User key convention

User-defined profile keys SHOULD follow the `<machine>__<material>[__<brand>]` lexical convention (double-underscore separator). The loader treats every top-level key as opaque, so the convention is purely documentary — but the convention keeps profile names collision-free against hyphenated machine names and shell-glob-safe. Examples:

- `bambu_p1s__pla_overture`
- `ender3__petg_polymaker`
- `prusa_mk4__pla`

The shipped keys (`fdm_standard`, `resin_precise`, `cnc`, `petg`, `pla`, `tpu_95a`, `tpu_72d`, `abs_asa`) are process and material-class starting-point categories (never using `__`) and are exempt from the per-machine user convention.

### Null and type-mismatch are hard errors

A `null` leaf or a type-mismatched override (e.g. user puts a primitive where the shipped profile has a dict) raises `ValueError` with the JSON-pointer-style key path. Silent "reset to default via null" is too easy a foot-gun and `null` is not a tolerance-domain-valid value. See [`_deep_merge_profiles` branches (e) and (f)](../vibe_cading/print_settings.py#L355-L375).

### Unknown leaf keys silently pass through

A typo'd override (`{"slip": {"radail": 0.11}}`) is loaded into the merged dict but never read — `_fitgrade_from_dict` reads only the known field names `radial`, `axial`, `slot`. Your calibration is silently dropped. If a calibrated value doesn't seem to take effect, check your override for typos.

---

## 6. When to Add a New Consumer / New Knob

### Adding a new model class

Pick the grade based on the **intended fit physics**, not by which other consumer happens to read the same field:

- A through-hole the screw floats in → `free`.
- A bearing seat or peg-in-socket → `slip`.
- A press-in nut pocket or hammered insert → `press`.

Then pick the allowance dimension:

- Round / polygonal cross-section diameter → `radial`.
- Depth or floor along the cut axis → `axial`.
- Narrow `+` cross slot width (FDM-only failure mode) → `slot` (on top of `radial`).

Resolve the profile via the canonical helper in [`print_settings.py`](../vibe_cading/print_settings.py#L858) — accept a `profile: ProfileSpec = None` argument (`ToleranceProfile | str | None`, defaulting to `None`) and call [`resolve_profile(profile)`](../vibe_cading/print_settings.py#L858), which returns a `ToleranceProfile` unchanged, looks up a string name via `get_profile(name)`, falls back to the active `PRINT_PROFILE` / `"fdm_standard"` when `None`, and raises `TypeError` on any other type. Where a class accepts `profile` at both construction and `.to_cutter(profile=None)` (such as [`holes.py`](../vibe_cading/mechanical/holes.py)), preserve two-tier precedence via `resolve_profile(self._profile if profile is None else profile)`. For sandboxed / offline builds, [`vibe_cading/tools/design_build.py`](../vibe_cading/tools/design_build.py) additionally supports `--strict-profile`, `--no-user-profiles`, `--profile @/path/profile.json` snapshot replay (`load_profile_file`), and empirical runtime read-tracking (`track_profile_reads`).

### When NOT to add a new field to `FitGrade`

Most new consumers reuse the existing three fields. Adding a brand-new `FitGrade` field (e.g. a hypothetical `bridge` for over-bridge sag) is a structural change that requires a design-flow consult, because:

- Every shipped profile in `_FALLBACK_PROFILES` needs a sensible value for the new field.
- The T9b snapshot test pins all 72 leaf-floats (8 profiles × 9) plus each profile's `process` — a new field adds a column to every row.
- The user override-merge contract needs documenting for the new field.
- Calibration tooling needs a new walk command.

Before proposing a new field, check whether the physical failure mode is genuinely orthogonal to `radial` / `axial` / `slot` — `slot` was added because narrow-cross-slot corner blowout can't be modeled by widening `radial` alone. A field that adjusts the *same* physical surface as an existing one should reuse the existing knob.

A related anti-pattern: do not promote a geometric default (a corner fillet radius, a chamfer size, an internal rib width) to a `FitGrade` field just because one printer wants a different value. If the parameter does not participate in the fit envelope — i.e. it does not enter a clearance computation against a mating Lego or hardware dimension — it belongs as a per-class constructor kwarg with a shipped default, like `TechnicAxleHole.concave_radius`. The shipped default is best-current-evidence on the maintainer's calibrated stack; per-printer divergence is handled by passing the kwarg at the call site, not by adding a profile-level field that every shipped profile must then carry a value for. See the 2026-05-28 design dialog ([`docs/design_plans/2026-05-28-concave-radius-default_design.md`](design_plans/2026-05-28-concave-radius-default_design.md)) for the worked example.
