# Print Tolerances Reference

This document is the single reference for the project's print-tolerance taxonomy: the `FitGrade` × `{free, slip, press}` × `{radial, axial, slot}` matrix that every model class reads through [`resolve_profile()`](../vibe_cading/print_settings.py#L880) / [`get_profile()`](../vibe_cading/print_settings.py#L818). It covers both *what each knob means* (and which models read it) and the *calibration workflow* (§4) for tuning each knob against a printed gauge.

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

Read [`_FALLBACK_PROFILES["fdm_standard"]`](../vibe_cading/print_settings.py#L629) for the source-of-truth values:

- **`free` is three times looser than `slip`** (`0.15` vs `0.05`). A screw shank passing through a hole has all the headroom it wants — the walls are not load-bearing — so we err generously. A slip-fit bearing seat is dimensionally meaningful — the wall *is* the contact surface — so we err tight.
- **`press` is the tightest** (`0.04`). A press joint relies on interference; *adding* radial clearance defeats it. The shipped value is calibrated assuming a typical FDM `0.4 mm` nozzle's hole-shrink behavior, so the printed hole still binds. On a printer that prints holes oversize you may need `press.radial` slightly negative — calibrate with [`vibe_cading/tools/calibrate.py press`](../vibe_cading/tools/calibrate.py).

### Worked example (one consumer per grade)

| Grade   | Consumer call site                                       | Formula                                                       | M3 nominal | Printed diameter (`fdm_standard`) |
|---------|----------------------------------------------------------|---------------------------------------------------------------|------------|------------------------------------|
| `free`  | [`ClearanceHole.to_cutter`](../vibe_cading/mechanical/holes.py#L65) | `r = D/2 + profile.free.radial`                               | D = 3.2 mm | 3.20 + 2·0.15 = **3.50 mm**        |
| `slip`  | [`Bearing.shaft_cutter`](../vibe_cading/mechanical/bearings.py#L159) | `r = D_inner/2 + profile.slip.radial`                         | D = 5.0 mm | 5.00 + 2·0.05 = **5.10 mm**        |
| `slip`  | [`TechnicPinHole.standard`](../vibe_cading/lego/cutters/technic_pin_hole.py) (default) | `bore = PIN_HOLE_DIAMETER + 2 * profile.slip.radial`         | D = 4.8 mm | 4.80 + 2·0.05 = **4.90 mm**        |
| `press` | [`Bearing.outer_pocket`](../vibe_cading/mechanical/bearings.py#L90) (default `fit=`) | `r = D_outer/2 + profile.press.radial`                        | D = 10.0 mm | 10.00 + 2·0.04 = **10.08 mm**     |

(`+0.04` on a press pocket sounds like it *loosens* the joint — it does, by exactly enough that an OD-`10.00 mm` bearing presses into a `10.08 mm` printed hole rather than failing to insert at all. Recalibrate against your own printer with [`vibe_cading/tools/calibrate.py press`](../vibe_cading/tools/calibrate.py).)

---

## 2. The Three Allowances: `radial` / `axial` / `slot`

Each `FitGrade` carries three orthogonal numeric fields (see [`FitGrade`](../vibe_cading/print_settings.py#L241-L260)). They are independent because they map to physically distinct FDM failure modes — radial can't compensate for layer-line sag, and slot can't compensate for round-feature shrink. A consumer reads only the fields its geometry needs.

### 2.1 `radial` — half-extra-material on diameter

**What it modifies:** cross-section diameter of any round, polygonal, or width-defined feature. Half-extra-material per side: a `+0.15 mm` radial widens a hole's diameter by `0.30 mm` (or, equivalently, a shaft's diameter by `0.30 mm` when negative).

**Why it's a separate knob:** radial captures the dominant FDM error mode — wall-thickness shrink from extrusion-width overshoot on the perimeter pass. It's the knob most users actually calibrate.

**Shipped `fdm_standard` values:** `free=0.15`, `slip=0.05`, `press=0.04`.

**Consumers (sample — every `.to_cutter()` in the library reads this field):**

| Consumer                                                                                       | Grade   | Reference                                                                                        |
|------------------------------------------------------------------------------------------------|---------|--------------------------------------------------------------------------------------------------|
| `ClearanceHole.to_cutter`                                                                      | `free`  | [`holes.py:65`](../vibe_cading/mechanical/holes.py#L65)                                          |
| `CounterboreHole.to_cutter` (shaft + head)                                                     | `free`  | [`holes.py:137`](../vibe_cading/mechanical/holes.py#L137)                                        |
| `TeardropHole.to_cutter`                                                                       | `free`  | [`holes.py:221`](../vibe_cading/mechanical/holes.py#L221)                                        |
| `SlottedHole.to_cutter`                                                                        | `free`  | [`holes.py:265`](../vibe_cading/mechanical/holes.py#L265)                                        |
| `CaptiveNutPocket.to_cutter`                                                                   | `free`  | [`holes.py:433`](../vibe_cading/mechanical/holes.py#L433)                                        |
| `TaperedHole.to_cutter` (top + bottom radii)                                                   | `free`  | [`holes.py:313`](../vibe_cading/mechanical/holes.py#L313)                                        |
| `Keyhole.to_cutter` (head + shaft)                                                             | `free`  | [`holes.py:377`](../vibe_cading/mechanical/holes.py#L377)                                        |
| `MetricMachineScrew.to_cutter` (delegates to `CounterboreHole`)                                | `free`  | [`screws/metric.py`](../vibe_cading/mechanical/screws/metric.py)                                 |
| `MetricHexNut.to_cutter(fit="captive")`                                                        | `free`  | [`nuts/metric.py`](../vibe_cading/mechanical/nuts/metric.py) (via `CaptiveNutPocket`)            |
| `MetricHexNut.to_cutter(fit="press")` (synthesises `prof.press` onto `effective.free`)         | `press` | [`nuts/metric.py`](../vibe_cading/mechanical/nuts/metric.py)                                     |
| `MetricSquareNut.to_cutter`                                                                    | `free`  | [`nuts/metric.py`](../vibe_cading/mechanical/nuts/metric.py)                                     |
| `TNut.to_cutter` (pocket + slot)                                                               | `free`  | [`nuts/tnut.py`](../vibe_cading/mechanical/nuts/tnut.py)                                         |
| `Bearing.outer_pocket` (chooses grade by `fit=` kwarg, default `"press"`)                      | `press`*| [`bearings.py:90`](../vibe_cading/mechanical/bearings.py#L90)                                    |
| `Bearing.shaft_cutter`                                                                         | `slip`  | [`bearings.py:159`](../vibe_cading/mechanical/bearings.py#L159)                                  |
| `DiscMagnet.to_cutter`                                                                         | `slip`  | [`magnets.py:35`](../vibe_cading/mechanical/magnets.py#L35)                                      |
| `BarMagnet.to_cutter`                                                                          | `slip`  | [`magnets.py:101`](../vibe_cading/mechanical/magnets.py#L101)                                    |
| `HexStandoff.to_cutter`                                                                        | `free`  | [`standoffs.py`](../vibe_cading/mechanical/standoffs.py)                                         |
| `CableClip` (cable saddle bore, ear teardrop bores, and `to_cutter()`)                         | `free`  | [`cable_clip.py:299`](../vibe_cading/mechanical/enclosures/cable_clip.py#L299)                   |
| `Shaft.to_cutter` (servo shaft bore cutter; explicit `clearance=` overrides `free.radial`)     | `free`  | [`shaft.py:100`](../vibe_cading/lego_adapters/servos/shaft.py#L100)                              |
| `PrintInPlaceHinge` (clearance + face gap)                                                     | `free`  | [`hinge.py:69`](../vibe_cading/mechanical/hinge.py#L69)                                          |
| `TechnicAxleHole` (`TIP_TO_TIP` cross envelope; chooses grade by `fit=` kwarg)                 | `slip`* | [`technic_axle_hole.py`](../vibe_cading/lego/cutters/technic_axle_hole.py)                       |
| `TechnicPinHole.standard` (round pin socket bore; chooses grade by `fit=` kwarg; counterbore stays at nominal) | `slip`* | [`technic_pin_hole.py`](../vibe_cading/lego/cutters/technic_pin_hole.py)                         |
| `FreespinHexHub` / `HexHubNut` (blind bearing pocket lateral inflation; native workplane cut, formula shared via `Bearing.blind_pocket_dims`, not `Bearing.outer_pocket`) | `free`  | [`bearings.py:123`](../vibe_cading/mechanical/bearings.py#L123)                                  |
| `BearingHexHousing` (shaft-side bearing pocket, calls `Bearing.outer_pocket(fit="free")`)      | `free`  | [`bearing_hex_housing.py`](../vibe_cading/rc/hex_hub_bearing/bearing_hex_housing.py)              |

\* `TechnicAxleHole` and `TechnicPinHole` both default to `slip` but accept `fit="free"` / `fit="press"`; the grade selection happens at construction. `Bearing.outer_pocket` similarly defaults to `press` but accepts `fit="free"` — `BearingHexHousing` is the first `free`-grade caller (see the two new rows above).

### 2.2 `axial` — extra material along the cut axis (typically Z)

**What it modifies:** depth of a counterbore, pocket, or recess along the cut axis. A `+0.20 mm` axial on a counterbore extends the head recess `0.20 mm` deeper so the head sits flush rather than proud.

**Why it's a separate knob:** radial alone can't compensate for layer-line sag. On an FDM printer the *bottom* of a downward-facing pocket sags slightly into the support, leaving the pocket shallower than designed. The fix is geometric (deepen the pocket), not radial. The two failure modes are independent — a printer that bores holes spot-on radially can still sag pockets axially.

**Shipped `fdm_standard` values:** `free=0.20`, `slip=0.20`, `press=0.20` (uniform across grades — the failure mode is layer-line behavior, not fit-grade).

**Consumers:**

| Consumer                                                                                       | Grade   | Reference                                                                                        |
|------------------------------------------------------------------------------------------------|---------|--------------------------------------------------------------------------------------------------|
| `CounterboreHole.to_cutter` (head recess depth: `z_recess = -tol.free.axial`)                  | `free`  | [`holes.py:137`](../vibe_cading/mechanical/holes.py#L137)                                        |
| `MetricMachineScrew.to_cutter` (head recess; delegates to `CounterboreHole`)                   | `free`  | [`screws/metric.py`](../vibe_cading/mechanical/screws/metric.py)                                 |
| `MetricHexNut.to_cutter` (pocket depth inflation)                                              | `free`  | [`nuts/metric.py`](../vibe_cading/mechanical/nuts/metric.py)                                     |
| `MetricSquareNut.to_cutter`                                                                    | `free`  | [`nuts/metric.py`](../vibe_cading/mechanical/nuts/metric.py)                                     |
| `TNut.to_cutter` (depth inflation per side)                                                    | `free`  | [`nuts/tnut.py`](../vibe_cading/mechanical/nuts/tnut.py)                                         |
| `Bearing.outer_pocket` (depth clearance; chooses grade by `fit=` kwarg, default `"press"`)     | `press`*| [`bearings.py:90`](../vibe_cading/mechanical/bearings.py#L90)                                    |
| `DiscMagnet.to_cutter` (depth clearance)                                                       | `slip`  | [`magnets.py:35`](../vibe_cading/mechanical/magnets.py#L35)                                      |
| `BarMagnet.to_cutter` (Z clearance)                                                            | `slip`  | [`magnets.py:101`](../vibe_cading/mechanical/magnets.py#L101)                                    |
| `HexStandoff.to_cutter` (depth allowance)                                                      | `free`  | [`standoffs.py`](../vibe_cading/mechanical/standoffs.py)                                         |
| `FreespinHexHub` / `HexHubNut` (bearing pocket axial — `prof.free.axial + proud_margin`, `proud_margin=0.5` default; formula shared via `Bearing.blind_pocket_dims`) | `free`  | [`bearings.py:123`](../vibe_cading/mechanical/bearings.py#L123)                                  |
| `BearingHexHousing` (depth clearance, calls `Bearing.outer_pocket(fit="free")`)                | `free`  | [`bearing_hex_housing.py`](../vibe_cading/rc/hex_hub_bearing/bearing_hex_housing.py)              |

Most through-hole consumers (`ClearanceHole`, `TeardropHole`, `CableClip.to_cutter`, etc.) do *not* read `axial` — they bake a fixed 100 mm overcut on both ends instead (see [`holes.py:30`](../vibe_cading/mechanical/holes.py#L30)).

### 2.3 `slot` — extra half-width applied **only** to narrow slots

**What it modifies:** an *additional* half-width on top of `radial`, applied **only** to narrow-slot widths (currently the arm width of a Lego Technic `+` cross axle hole).

**Why it's a separate knob:** a narrow `+` cross slot prints tighter on FDM than the round envelope of the same nominal — corner blowout from the perimeter tool path closes the slot more aggressively than it closes a circular hole. The two failure modes are physically distinct, so they need distinct knobs. See the [`FitGrade.slot` docstring](../vibe_cading/print_settings.py#L251-L260) for the rationale.

**Shipped `fdm_standard` values:** `free=0.0`, `slip=0.10`, `press=0.0`. Only the `slip.slot=0.10` is non-zero — the FDM conservative floor for slip-fit Lego axle holes. Resin and CNC profiles ship all-zero (no narrow-slot failure mode on those processes).

**Consumers (today: exactly one):**

| Consumer                                            | Field           | Reference                                                                            |
|-----------------------------------------------------|-----------------|--------------------------------------------------------------------------------------|
| `TechnicAxleHole.ARM_WIDTH` (the narrow `+` arms)   | `grade.slot`    | [`technic_axle_hole.py:145`](../vibe_cading/lego/cutters/technic_axle_hole.py#L145)  |

A new consumer that reads `slot` would be any cutter whose narrow-slot geometry experiences corner blowout — for example a future `TechnicAxleStub` or any custom narrow-`+` profile. Round-envelope features (everything else in the library today) leave `slot` at its `0.0` default and read only `radial` + `axial`.

---

## 3. Shipped Profile Reference

The four shipped profiles in [`_FALLBACK_PROFILES`](../vibe_cading/print_settings.py#L629-L657) resolve to the following 36 leaf-float values when passed through [`_profile_from_nested`](../vibe_cading/print_settings.py#L343) (i.e. the per-field defaults in [`_fitgrade_from_dict`](../vibe_cading/print_settings.py#L319) fill any missing leaf with `0.0`). These tuples are pinned in [`tests/test_tolerance_profile.py`](../tests/test_tolerance_profile.py) T9b — `test_shipped_profiles_pinned_tuples` — and a regression in any of the values fails that test loudly.

| Profile          | `free.radial` | `free.axial` | `free.slot` | `slip.radial` | `slip.axial` | `slip.slot` | `press.radial` | `press.axial` | `press.slot` |
|------------------|---------------|--------------|-------------|---------------|--------------|-------------|----------------|---------------|--------------|
| `fdm_standard`   | 0.15          | 0.20         | 0.0         | 0.05          | 0.20         | **0.10**    | 0.04           | 0.20          | 0.0          |
| `resin_precise`  | 0.05          | 0.05         | 0.0         | 0.03          | 0.05         | 0.0         | 0.02           | 0.05          | 0.0          |
| `cnc`            | 0.02          | 0.0          | 0.0         | 0.01          | 0.0          | 0.0         | 0.0            | 0.0           | 0.0          |
| `petg`           | 0.20          | 0.25         | 0.0         | 0.15          | 0.25         | **0.15**    | 0.06           | 0.25          | 0.0          |

**How to read the table:**

- `fdm_standard` is the safest generic-FDM default — loosest radials and largest axials, plus the conservative narrow-slot floor on `slip.slot`. It's also the hardcoded fallback when no profile name is configured (see [`get_default_profile_name`](../vibe_cading/print_settings.py#L223)).
- `resin_precise` is ~3× tighter radially and ~4× tighter axially than `fdm_standard` — resin parts shrink uniformly and don't sag.
- `cnc` is ~10× tighter than `fdm_standard` and the only profile that ships `press.radial=0.0` — on a machined part the nominal IS the final dimension.
- `petg` is looser than `fdm_standard` on every radial and axial field and on `slip.slot` — PETG strings and oozes more than PLA on the same nozzle/temp, so a free/slip fit under-tolerances more readily if given PLA-grade clearances. `press.radial` gets a smaller absolute bump (+0.02 mm) than `free`/`slip` (+0.05 / +0.10 mm), since PETG's own flexibility already tolerates a snugger fit without cracking (unlike brittle PLA). Intended as the material default for parts documented as PETG-appropriate (e.g. heat-adjacent RC mounts), not a general FDM replacement for `fdm_standard`.

---

## 4. Calibration: When to Tune vs Use Defaults

The project ships defaults forgiving enough that most users never tune — only the fussy fits earn a calibration cycle. The fewer the knobs a user must measure, the more reliably the system works out-of-the-box.

### User-tunable knobs (calibration helper coverage)

[`vibe_cading/tools/calibrate.py`](../vibe_cading/tools/calibrate.py) supports both per-knob calibration (`free`, `press`, `slip`, `all`) and single-print all-in-one calibration (`profile` against [`ProfileCalibrationGauge`](../vibe_cading/mechanical/calibration/profile_calibration_gauge.py)):

| Knob / mode   | Why it earns a calibration cycle                                                                            | Calibration command                            |
|---------------|-------------------------------------------------------------------------------------------------------------|------------------------------------------------|
| `profile`     | All-in-one M3-screw calibration (`press`/`slip`/`free` radial + `axial` + optional `slip.slot`) in one print. | `python3 vibe_cading/tools/calibrate.py profile` |
| `free.radial` | M3 clearance holes are the most common consumer — wrong here, every plate binds.                            | `python3 vibe_cading/tools/calibrate.py free`    |
| `press.radial`| Press fits are unforgiving: too loose and the nut spins, too tight and the print cracks.                    | `python3 vibe_cading/tools/calibrate.py press`   |
| `slip.radial` | Lego axle slip fit is the canonical "must feel right" interface — opt-in only.                              | `python3 vibe_cading/tools/calibrate.py slip`    |

The helper guides you through measuring the best-fitting variant, back-solves radial allowances via `radial = (D − N) / 2` against the live source-of-truth nominal, and atomically writes the result to your `print_profiles_user.json` via field-level merge.

#### New-contributor quick start

After cloning:

1. Copy `print_profiles.json.example` → `local/print_profiles_user.json` (shared across linked `.worktrees/<slug>` worktrees; XDG `${XDG_CONFIG_HOME:-~/.config}/vibe-cading/print_profiles_user.json` serves as fallback for wheel-only installs outside a checkout).
2. Export a calibration gauge to STEP and print it on your machine — e.g. the all-in-one M3 gauge:
   `python3 vibe_cading/tools/render_3d.py vibe_cading.mechanical.calibration.profile_calibration_gauge.ProfileCalibrationGauge --export tmp/profile_gauge.step`
   (or a standalone gauge such as `vibe_cading.lego.axle_hole_gauge.AxleHoleGauge`; preview first with `vibe_cading/tools/preview.py … --views iso_ne`).
3. Run the matching calibration: `python3 vibe_cading/tools/calibrate.py profile` (or `slip` / `free` / `press`) — it writes the measured values into your `local/print_profiles_user.json`.
4. Set `PRINT_PROFILE=<your_profile>` in `.env` (defaults to `fdm_standard`).

`slip.radial` is the one knob almost everyone re-tunes; `free` and `press` defaults work for most rigid-PLA printers out of the box (compliant filaments like TPU 72D benefit from calibrating all three radial grades via `ProfileCalibrationGauge`).

#### Default gauges and nominal sources

Each calibratable knob / mode has a default gauge and live nominal source(s):

| Knob / mode   | Gauge                                                                  | Nominal source                                          |
|---------------|------------------------------------------------------------------------|---------------------------------------------------------|
| `profile`     | `ProfileCalibrationGauge` (all-in-one M3 screw; optional `include_slot=True`) | M3 `major = 3.0 mm` (or `--shank-diameter`) for `press`/`slip`, `clearance = 3.2 mm` for `free`; `Z+` row verifies `socket_head_h = 3.0 mm` flush seating |
| `free.radial` | `MThreeClearanceGauge` (M3 clearance hole)                             | `METRIC_SIZES["M3"]["clearance"] = 3.2 mm`              |
| `press.radial`| `MThreeNutPocketGauge` (M3 nut press-fit pocket)                       | `MetricHexNut.DIMENSIONS["M3"]["width_flats"] = 5.5 mm` |
| `slip.radial` | `AxleHoleGauge` (Lego axle slip fit — opt-in)                          | `AXLE_HOLE_TIP_TO_TIP = 4.80 mm`                        |

Print the gauge first with `python3 vibe_cading/tools/preview.py <module.path.GaugeClass> --views iso_ne`, then run the matching `calibrate.py <knob>`. One-shot non-interactive forms:

```bash
python3 vibe_cading/tools/calibrate.py free --diameter 3.30 --yes \
    --profile bambu_p1s__pla_overture

python3 vibe_cading/tools/calibrate.py profile \
    --press-diameter 2.90 --slip-diameter 3.05 --free-diameter 3.30 \
    --yes --profile bambu_p1s__tpu72d
```

> **Single-pass M3 gauge notes (`calibrate.py profile`):**
> - **Rolled M3 thread diameter:** Standard 6g M3 screw threads measure `2.874–2.980 mm` OD (under the `3.00 mm` nominal). Use the smooth unthreaded shoulder if your screw has one, or measure the tested shank with calipers and pass `--shank-diameter <mm>` so `press.radial` and `slip.radial` are not biased tight.
> - **Consumer geometry semantics:** `profile` mode calibrates `press.radial` and `slip.radial` from a round M3 shank as a fast single-print baseline. For critical hex-nut press pockets (`MetricHexNut`, `width_flats = 5.5 mm`) or Lego Technic axles (`AxleHoleGauge`, `4.80 mm`), the standalone `calibrate.py press` and `calibrate.py slip` gauges remain the canonical hardware-specific instruments.

For the slip-fit calibration procedure (axle judging criteria), see [docs/lego-technic.md](lego-technic.md) → *Tuning Tolerances*.

### Optional / default-floor knobs

- **`slip.slot = 0.10`** on `fdm_standard` — the conservative narrow-slot floor for FDM Lego axle holes. Not included on the default `ProfileCalibrationGauge` (`include_slot=False`); pass `include_slot=True` (and `calibrate.py profile --slot <val>`) or override `slip.slot` in `print_profiles_user.json` (see §5 below) if tuning Lego Technic cross-axle fits. The `S+` cross-slot row uses a fixed universal baseline `slot_slip_radial = 0.05 mm` so a single exported gauge works across all printers and filaments without re-exporting. Because `TechnicAxleHole` sizes `ARM_WIDTH` from `slip.radial + slip.slot` and `TIP_TO_TIP` from `slip.radial`, passing `--slot` in the same run that sets `slip.radial != 0.05` automatically compensates `slip.slot` by `r_built - r_new` (override `r_built` with `--slot-built-radial` for custom Stage 2 gauges) to preserve the approved `ARM_WIDTH`, and warns that `TIP_TO_TIP` shifts; for critical Technic fits, re-verify with a Stage 2 gauge built at `slot_slip_radial=<new slip.radial>` or `calibrate.py slip`.
- **`free.axial` / `slip.axial` / `press.axial`** — all shipped at `0.20` mm on `fdm_standard`. The `Z+0.00 .. Z+0.60 mm` (0.20 mm layer-aligned) counterbore row on `ProfileCalibrationGauge` verifies flush head seating rather than replacing `axial` by default (`calibrate.py profile` does not prompt for `axial` interactively). ISO 4762 M3 socket head height runs `2.86–3.00 mm` and top-entry counterbores do not measure downward-facing ceiling sag, so keep `0.20` mm unless you observe binding; explicit `calibrate.py profile --axial <val>` writes all three grades and warns if `< 0.20` mm.

---

## 5. User Override Patterns (the field-level merge contract)

User overrides in `print_profiles_user.json` recursively deep-merge onto the shipped defaults, **leaf-wins**. You override exactly the knob you measured; siblings inherit. See [`_deep_merge_profiles`](../vibe_cading/print_settings.py#L387) for the full semantics.

**File resolution order (first existing file wins — layers are not merged):**
1. `VIBE_PRINT_PROFILES_USER_PATH` env var (explicit file path, if set and exists).
2. `VIBE_USER_CONFIG_DIR` env var — checks **only** `<dir>/print_profiles_user.json` and returns `None` if absent (short-circuits fallthrough for airtight test/CI isolation).
3. Current working directory: `./local/print_profiles_user.json`, then legacy `./print_profiles_user.json`.
4. Active checkout root: `<repo-root>/local/print_profiles_user.json`, then legacy `<repo-root>/print_profiles_user.json`.
5. Primary checkout root (when running inside a linked git worktree): `<primary-root>/local/print_profiles_user.json`, then legacy `<primary-root>/print_profiles_user.json`.
6. XDG fallback (wheel-only installs outside a checkout): `${XDG_CONFIG_HOME:-~/.config}/vibe-cading/print_profiles_user.json` (ignoring relative `XDG_CONFIG_HOME` per XDG spec).

Keeping your calibrated file at `<primary-root>/local/print_profiles_user.json` lets every linked git worktree and Docker bind-mount share one gitignored file without symlinks. `vibe_cading/tools/calibrate.py` updates the existing resolved file in place (honoring explicit `VIBE_PRINT_PROFILES_USER_PATH` or `VIBE_USER_CONFIG_DIR` even before creation), and defaults to `<primary-root>/local/print_profiles_user.json` when no user file exists yet (or the XDG path in a wheel-only install).

### Worked example: a fresh user-key entry

```jsonc
// print_profiles_user.json
{
  "bambu_p1s__pla_overture": {
    "slip": { "radial": 0.11 }
  }
}
```

Resolved `ToleranceProfile.slip` for `bambu_p1s__pla_overture`:

| Field         | Resolved value | Source                                                                                  |
|---------------|----------------|------------------------------------------------------------------------------------------|
| `slip.radial` | `0.11`         | User override.                                                                           |
| `slip.axial`  | `0.0`          | **`_fitgrade_from_dict` safety default** — NOT the shipped `fdm_standard.slip.axial=0.20`. |
| `slip.slot`   | `0.0`          | **`_fitgrade_from_dict` safety default** — NOT the shipped `fdm_standard.slip.slot=0.10`. |

### Critical: field-level merge inherits from the **matched parent key**, not the `fdm_standard` floor

The deep-merge walks per-top-level-key. A fresh `bambu_p1s__pla_overture` entry has *no* shipped sibling to inherit from — the merge takes the user dict verbatim, and the per-field defaults in [`_fitgrade_from_dict`](../vibe_cading/print_settings.py#L319) (where `default_slot=0.0`) fill in the missing leaves. The shipped `fdm_standard.slip.slot=0.10` floor does **not** carry over.

This is the **surface-not-seed** contract the calibration helper warns about. If you want the FDM narrow-slot floor in your custom profile, you must restate it explicitly:

```jsonc
// print_profiles_user.json — explicit floor copy
{
  "bambu_p1s__pla_overture": {
    "slip": { "radial": 0.11, "slot": 0.10 }
  }
}
```

If you instead override **inside** the shipped `fdm_standard` key — `{"fdm_standard": {"slip": {"radial": 0.11}}}` — the deep-merge **does** inherit siblings from the shipped grade, because there's a matched parent dict to recurse into. See `test_deep_merge_leaf_wins` in [`tests/test_tolerance_profile.py:396`](../tests/test_tolerance_profile.py#L396) for the pinned dict assertion.

### User key convention

User-defined profile keys SHOULD follow the `<machine>__<material>[__<brand>]` lexical convention (double-underscore separator). The loader treats every top-level key as opaque, so the convention is purely documentary — but the convention keeps profile names collision-free against hyphenated machine names and shell-glob-safe. Examples:

- `bambu_p1s__pla_overture`
- `ender3__petg_polymaker`
- `prusa_mk4__pla`

The shipped keys (`fdm_standard`, `resin_precise`, `cnc`, `petg`) are coarse-default categories and exempt from the convention.

### Null and type-mismatch are hard errors

A `null` leaf or a type-mismatched override (e.g. user puts a primitive where the shipped profile has a dict) raises `ValueError` with the JSON-pointer-style key path. Silent "reset to default via null" is too easy a foot-gun and `null` is not a tolerance-domain-valid value. See [`_deep_merge_profiles` branches (e) and (f)](../vibe_cading/print_settings.py#L432-L452).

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

Resolve the profile via the canonical helper in [`print_settings.py`](../vibe_cading/print_settings.py#L880) — accept a `profile: ProfileSpec = None` argument (`ToleranceProfile | str | None`, defaulting to `None`) and call [`resolve_profile(profile)`](../vibe_cading/print_settings.py#L880), which returns a `ToleranceProfile` unchanged, looks up a string name via `get_profile(name)`, falls back to the active `PRINT_PROFILE` / `"fdm_standard"` when `None`, and raises `TypeError` on any other type. Where a class accepts `profile` at both construction and `.to_cutter(profile=None)` (such as [`holes.py`](../vibe_cading/mechanical/holes.py)), preserve two-tier precedence via `resolve_profile(self._profile if profile is None else profile)`. For sandboxed / offline builds, [`vibe_cading/tools/design_build.py`](../vibe_cading/tools/design_build.py) additionally supports `--strict-profile`, `--no-user-profiles`, `--profile @/path/profile.json` snapshot replay (`load_profile_file`), and empirical runtime read-tracking (`track_profile_reads`).

### When NOT to add a new field to `FitGrade`

Most new consumers reuse the existing three fields. Adding a brand-new `FitGrade` field (e.g. a hypothetical `bridge` for over-bridge sag) is a structural change that requires a design-flow consult, because:

- Every shipped profile in `_FALLBACK_PROFILES` needs a sensible value for the new field.
- The T9b snapshot test pins all 36 leaf-floats (4 profiles × 9) — a new field adds a column to every row.
- The user override-merge contract needs documenting for the new field.
- Calibration tooling needs a new walk command.

Before proposing a new field, check whether the physical failure mode is genuinely orthogonal to `radial` / `axial` / `slot` — `slot` was added because narrow-cross-slot corner blowout can't be modeled by widening `radial` alone. A field that adjusts the *same* physical surface as an existing one should reuse the existing knob.

A related anti-pattern: do not promote a geometric default (a corner fillet radius, a chamfer size, an internal rib width) to a `FitGrade` field just because one printer wants a different value. If the parameter does not participate in the fit envelope — i.e. it does not enter a clearance computation against a mating Lego or hardware dimension — it belongs as a per-class constructor kwarg with a shipped default, like `TechnicAxleHole.concave_radius`. The shipped default is best-current-evidence on the maintainer's calibrated stack; per-printer divergence is handled by passing the kwarg at the call site, not by adding a profile-level field that every shipped profile must then carry a value for. See the 2026-05-28 design dialog ([`docs/design_plans/2026-05-28-concave-radius-default_design.md`](design_plans/2026-05-28-concave-radius-default_design.md)) for the worked example.
