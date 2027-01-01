# 3D Helical Screw Threads

The `vibe_cading.mechanical.threads` package generates exact, zero-dependency 3D B-Rep helical threads and phase-registered internal bore cutters using native `build123d` and OpenCASCADE.

Use `ScrewThread` for printable threaded bolts, nuts, caps, collars, leadscrews, and threaded bosses. For simplified cylindrical fasteners and clearance/tap hole cutters, see [docs/screws.md](screws.md).

## Architecture

- **`vibe_cading/mechanical/threads/spec.py`** — strictly kernel-free pure-math thread specifications (`ThreadSpec`, `ThreadClearance`) and nominal lookup tables (`ISO_METRIC_THREADS` for `M2`–`M24` coarse, `UTS_THREADS` for `4-40`–`1/2-13` UNC).
- **`vibe_cading/mechanical/threads/thread.py`** — lazy native `build123d` / OCCT generator (`ScrewThread`) conforming to `PartProtocol`, `CutterProtocol`, and `JointProtocol`. Builds a 1-lead ruled helical tile, applies tile-local `flat_sides` and conical end chamfers before tiling, and boundary-sews the stack into a single valid solid. Consumed by standard fasteners (`MetricMachineScrew`, `ImperialMachineScrew`, `SetScrew`, metric nuts), `ThreadedContainer`, and `DeskClampHook`.

## Coordinate System

- Thread axis runs along **`+Z`**, centred at `(0, 0)`, spanning **`Z ∈ [0, length]`**.
- **`.solid`**: nominal external thread (optionally shrunk radially by `external_clearance`, chamfered per `chamfer_ends`, and clipped on `±Y` per `flat_sides`).
- **`.male(overlap=1.0, *, chamfer_bottom=None)`**: external thread for unioning onto a host face at `Z = 0` — extends a root-radius cylindrical stub into `Z ∈ [-overlap, 0]` (clipped flush with `flat_sides` if active) and suppresses the bottom chamfer at `Z = 0` by default when `overlap > 0` (or inherits `chamfer_ends[0]` when `overlap == 0`; pass an explicit `bool` for `chamfer_bottom`, e.g. `chamfer_bottom=True` to keep a smooth conical lead-in above an exposed neck collar) while preserving the top tip chamfer at `Z = length`.
- **`.to_cutter(profile=None, *, fit=None, through=True, include_axial=False, chamfer_ends=False, phase_offset_z=None, entry_overcut=None, exit_overcut=None)`**: round internal thread bore cutter. Helical phase at `Z = 0` (or `Z = phase_offset_z`) matches `.solid` identically regardless of overcut depth:
  - `through=True` (default): spans `Z ∈ [-entry_overcut, length + exit_overcut]` (both overcuts default to `spec.lead`).
  - `through=False` (blind hole entering from `Z = 0`): overcuts entry into `[-entry_overcut, 0]` and terminates cleanly at `Z = length`.
  - `chamfer_ends=True` or `(bottom, top)`: adds conical lead-in countersinks (`>= 52°` from horizontal) at open mouth(s) to trim feather-edge helical starts.
  - `include_axial=True`: honors both `grade.radial` (flank-normal clearance) and `grade.axial` (total axial play).
  - Pass `continuous=True` on `ScrewThread(...)` (default on `ScrewThread.from_fdm_trapezoidal()`) to build one seam-free helical ribbon instead of 1-lead tiles.

## Thread Profiles (`ThreadSpec`)

Flank angles are measured from the **horizontal radial plane** perpendicular to the thread axis (`overhang_from_vertical = 90° - lower_flank_deg`):

| Factory | Profile | Flanks (`lower / upper`) | Overhang from vertical | Typical use |
|---|---|---|---|---|
| `ThreadSpec.iso_metric("M10")` | ISO 68-1 60° (`M2`–`M24`, `"M10x1.25"`, or `pitch=`) | `30° / 30°` | `60°` | Mating with printed nuts (or metal nuts with `external_clearance > 0`; M8+ printable) |
| `ThreadSpec.uts("3/8-16")` | UNC 60° (`4-40`–`1/2-13`, `#4-40`) | `30° / 30°` | `60°` | Imperial hardware (e.g. `3/8"-16` bolts; pass `external_clearance > 0` for metal nuts) |
| `ThreadSpec.fdm(20.0, pitch=3.0)` | FDM-optimized 95° coarse | `47.5° / 47.5°` | `42.5°` (`0.0 mm²` C1 overhang, bolt & nut) | Support-free upright printed caps, collars, jars |
| `ThreadSpec.fdm_trapezoidal(30.0, pitch=3.0)` | FDM blunt-crest trapezoidal (`>= 0.45 mm` crest/root flats) | `48.0° / 48.0°` | `42.0°` (`0.0 mm²` C1 overhang, bolt & nut) | Support-free jars (`ThreadedContainer`), clamp thumb screws (`DeskClampHook`) |
| `ThreadSpec.trapezoidal(16.0, 4.0)` | ISO 2904 Tr 30° (or `flank_angle_deg=29.0` Acme) | `15° / 15°` | `75°` | Power transmission / leadscrews (`depth = 0.5 * pitch`) |
| `ThreadSpec.buttress(20.0, 4.0)` | Asymmetric buttress | `47.5° / 7.0°` | `42.5°` external upright (`0.0 mm²` C1); flip nut 180° | High one-way axial load (`7°` load flank faces `+Z`) |

All factories accept `starts: int = 1` (multi-start, `lead = pitch * starts`) and `lefthand: bool = False`.

> **Buttress orientation & load direction:** The default `7.0°` load-bearing flank faces **`+Z`** (resisting load pushing a nut toward `-Z` / compressing a stud), while the `47.5°` lower flank prints support-free on the **external** thread upright. An internal buttress nut cut by `.to_cutter()` inverts the flank slopes and should be **flipped 180°** before printing (symmetric FDM 95° nuts print support-free in either orientation). For a tension bolt attached to a head at `Z = 0` via `.male()`, swap the flanks (`lower_flank_deg=7.0, upper_flank_deg=47.5`) and print tip-down.

## Horizontal-Print Bolts (`flat_sides`)

Vertical FDM bolts shear cleanly between Z layers under tension or torque. For strong printed bolts (e.g., M8/M10/`3/8"-16` replacement bolts), print the bolt **horizontally** with `flat_sides=0.10..0.15`:

```python
from vibe_cading.mechanical.threads import ScrewThread

# 60 mm M10x1.5 bolt clipped 12% off ±Y for a wide, support-free bed face
bolt_thread = ScrewThread.from_iso("M10", length=60.0, flat_sides=0.12)
solid = bolt_thread.solid  # |y| <= 4.40 mm; lay flat on -Y to print horizontally
```

- `flat_sides` clips `|y| <= r_crest * (1 - flat_sides)` symmetrically (valid range `[0.0, 0.35]`), creating a flat print bed surface while preserving roughly 70–80% of flank engagement in an `fdm_standard` nut across `flat_sides = 0.10..0.15`.
- `.to_cutter()` is always full round and ignores `flat_sides`.

## Tolerance Profiles & Clearance Guard

Internal thread clearances resolve via `vibe_cading.print_settings.resolve_profile` ([docs/print-tolerances.md](print-tolerances.md)) using two-tier precedence (`to_cutter(profile=...)` > `ScrewThread(..., profile=...)` > `PRINT_PROFILE` / `"fdm_standard"`):

- `fit="free"` (default) reads `profile.free.radial`; `fit="slip"` reads `profile.slip.radial`. Pass `include_axial=True` (or inspect `spec.clearance(profile, include_axial=True)` / `spec.radial_shift_for_clearance(c_rad, c_ax)`) to additionally guarantee total axial flank play `>= grade.axial`.
- Flank-normal clearance `c` converts to a pure radial shift `delta_r = c / sin(min(lower_flank_deg, upper_flank_deg))` so every flank clears perpendicularly by at least `c` (e.g., `2 * c` on 60° ISO flanks, `1.356 * c` on 95° FDM flanks). On very shallow flanks (such as a `7°` buttress or `15°` trapezoidal flank), this pure-radial shift produces noticeably looser axial play under `fit="free"` — prefer `fit="slip"` (or a coarser pitch) when tight axial backlash matters.
- **Mating printed bolts with metal nuts:** `.solid` is nominal (`external_clearance=0.0`) because internal clearance normally lives in `.to_cutter()`. When printing an external bolt to mate with an off-the-shelf metal nut, pass a non-zero `external_clearance` (typically `0.15–0.25 mm` depending on printer calibration).
- **Printability guard:** if `delta_r >= 0.75 * spec.thread_depth`, `.to_cutter()` raises `ValueError` instead of silently generating stripped, zero-engagement threads (for example, `M3×0.5` under `fdm_standard` `fit="free"` raises `ValueError`, while `profile="cnc"` succeeds).

## Examples

### Opt-in Fastener Integration (`render_threads=True` & `fit="threaded"`)

Standard fastener classes in [docs/screws.md](screws.md) (`MetricMachineScrew`, `ImperialMachineScrew`, `SetScrew`, `MetricHexNut`, `MetricNylocNut`, `MetricSquareNut`) default to `render_threads=False` (fast smooth cylinders) and delegate directly to `ScrewThread` when `render_threads=True` or `to_cutter(fit="threaded")` is requested. All threaded screw shafts, threaded nuts, and `fit="threaded"` cutters share world `Z = 0` phase registration:

```python
import build123d as bd
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.nuts import MetricHexNut
from vibe_cading.mechanical.screws import ImperialMachineScrew, MetricMachineScrew

# Printable horizontal-axis M10 bolt + matching M10 hex nut
bolt = MetricMachineScrew.from_size(
    "M10", length=50.0, head_type="socket", render_threads=True, flat_sides=0.12
).solid
nut = MetricHexNut.from_size(
    "M10", render_threads=True, thread_profile="fdm_standard"
).solid

# Direct 3D-threaded plate bore (including counterbore recess) for a 3/8-16 bolt
seat_bolt = ImperialMachineScrew.from_size(
    "3/8-16", length=25.0, head_type="socket", render_threads=True, flat_sides=0.12
)
plate = Solid.from_native(
    bd.Box(32.0, 32.0, 25.0, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))
)
threaded_plate = plate.cut(seat_bolt.to_cutter(profile="fdm_standard", fit="threaded"))
```

### Printed Bolt & Mating Nut

```python
import build123d as bd
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.threads import ScrewThread

thread = ScrewThread.from_iso("M10", length=18.0)
stud = thread.solid

# Cut a matching internal M10x1.5 nut block under the active print profile
align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
nut_blank = Solid.from_native(bd.Box(18.0, 18.0, 12.0, align=align_min))
nut = nut_blank.cut(ScrewThread.from_iso("M10", length=12.0).to_cutter(profile="fdm_standard"))
```

### Support-Free FDM Jar Cap & Blind Threaded Boss

```python
import build123d as bd
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.threads import ScrewThread

# 95 deg flanks -> 42.5 deg overhang from vertical -> passes dfam_check C1 with 0.0 mm^2 overhang
jar_neck = ScrewThread.from_fdm(major_diameter=30.0, length=12.0, pitch=3.0)
neck_on_jar = jar_neck.male(overlap=2.0)  # fuses cleanly onto jar shoulder at Z=0

# Blind internal cap cavity entering at Z=0, terminating cleanly at Z=12.0
align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
cap_blank = Solid.from_native(bd.Cylinder(radius=18.0, height=15.0, align=align_min))
cap = cap_blank.cut(jar_neck.to_cutter(profile="fdm_standard", through=False))
```
