# Screws and Standard Fasteners

This document explains how to use the procedural screw models to generate hardware and boolean cutting tools (holes) in your parametric designs.

## Overview

The screw package ([`vibe_cading/mechanical/screws/`](../vibe_cading/mechanical/screws/)) provides standard parametric fasteners — `MetricMachineScrew`, `ImperialMachineScrew`, `WoodScrew`, `PlasticsScrew`, and `SetScrew` (alongside `ScrewProtocol` and drive recess cutters in `drives.py`) — and a toolset for generating holes with calibrated clearances and countersinks/counterbores.

### Key Concepts

1.  **Fast Smooth Default + Opt-in 3D Threads (`render_threads=True`):** By default (`render_threads=False`), screw and nut models generate simplified cylindrical shafts/bores returned as backend-neutral [`vibe_cading.geometry.Solid`](../vibe_cading/geometry/solid.py) values so boolean operations stay fast and stable. Pass `render_threads=True` on `MetricMachineScrew`, `ImperialMachineScrew`, `SetScrew`, `MetricHexNut`, `MetricNylocNut`, or `MetricSquareNut` to generate exact 3D helical threads backed by [`vibe_cading.mechanical.threads`](threads.md) (or use `ScrewThread` directly for custom FDM 95°, trapezoidal, buttress, multi-start, or left-hand threads).
2.  **`to_cutter()`:** The primary use of a screw object is to call its `.to_cutter()` method. This generates the negative volume needed to subtract the screw's shape from your part — including `fit="threaded"` for phase-registered 3D internal thread bores.
3.  **Coordinate Z=0 is the Mating Surface:** For all screws, Z=0 represents the surface of the part the screw is entering.
    *   For a **countersunk (flat) head**, the top of the head is at Z=0. The head extends down into the part (-Z).
    *   For a **non-countersunk (socket/pan) head**, the bottom of the head is at Z=0. The head sits on top of the part (+Z), and the shaft extends down into the part (-Z).

## Generating Standard Screws

Instead of defining every constraint manually, use the provided subclasses with standard designations (`MetricMachineScrew`: `M2`–`M12`, `ImperialMachineScrew`: `4-40`–`3/8-16`, `SetScrew`: `M2`–`M12`, `MetricHexNut`: `M2`–`M12`, `MetricNylocNut`: `M2.5`–`M12`, `MetricSquareNut`: `M2`–`M10`).

### Metric Machine Screws

```python
from vibe_cading.mechanical.screws import MetricMachineScrew

# Create an M4 flat head (countersunk) screw, 12mm long (fast smooth cylinder by default)
m4_flat = MetricMachineScrew.from_size(size="M4", length=12.0, head_type="flat", drive_type="hex")

# Get the basic 3D shape representing the physical screw
solid = m4_flat.solid
```

### Opt-in Printable 3D Threaded Bolts & Nuts

Set `render_threads=True` on printable bolt/nut sizes (`M6`–`M12`, `5/16-18`, `3/8-16`). For strong horizontal-print FDM bolts (like replacement M10 or `3/8-16` toilet-seat bolts), add `flat_sides=0.10..0.15` to clip `±Y` bed-contact flats onto the threaded shaft while keeping the thread phase-registered to `Z = 0`:

```python
from vibe_cading.mechanical.nuts import MetricHexNut
from vibe_cading.mechanical.screws import ImperialMachineScrew, MetricMachineScrew

# Horizontal-print M10x1.5 bolt (flat_sides=0.12 clips ±Y bed flats for shear strength)
m10_bolt = MetricMachineScrew.from_size(
    "M10", length=50.0, head_type="socket", render_threads=True, flat_sides=0.12
).solid

# Matching M10x1.5 printed hex nut with active-profile internal thread clearance
m10_nut = MetricHexNut.from_size(
    "M10", render_threads=True, thread_profile="fdm_standard"
).solid

# US 3/8-16 UNC horizontal-print toilet-seat bolt (pass external_clearance=0.2 for a metal nut)
seat_bolt = ImperialMachineScrew.from_size(
    "3/8-16", length=60.0, head_type="pan", render_threads=True, flat_sides=0.12
).solid
```

> **Note:** Internal thread cutters on nuts and `to_cutter(fit="threaded")` inherit the `ScrewThread` printability guard — fine pitches such as `M3×0.5` raise `ValueError` under `fdm_standard` (`free`) and succeed under finer profiles like `"cnc"` or `"resin_precise"`.

### Wood / Self-Tapping Screws

```python
from vibe_cading.mechanical.screws import WoodScrew

# Create a 3/16" pan head wood screw, 1 inch (25.4mm) long
wood_screw = WoodScrew(size="3/16", length=25.4, head_type="pan", drive_type="phillips")
```

## Using `to_cutter()` for Holes

The most important feature of the screw class is generating the "cutter"—the negative space you subtract from your model.

A cutter automatically includes:
*   The shaft volume (scaled up for different fit types).
*   The head volume (to recess the head via a countersink or counterbore).
*   **Overcuts:** Infinite vertical extensions at the ends of the cutter so that boolean subtractions don't leave thin, non-manifold skins of material.

### Fits

The `fit` parameter determines how tight the hole is (`"clearance"`, `"tap"`, `"interference"`, and `"threaded"` apply to `MetricMachineScrew` and `ImperialMachineScrew`; `WoodScrew` supports `"clearance"` / `"tap"` / `"interference"`; `SetScrew.to_cutter()` accepts `"clearance"` / `"tap"` / `"threaded"`; and `PlasticsScrew.to_cutter()` defaults to `"tap"` and accepts `"clearance"` / `"tap"`):

1.  **`fit="clearance"`**: A loose hole meant for the screw to pass straight through. The hole diameter is larger than the thread's major diameter (e.g., 4.3mm for an M4).
2.  **`fit="tap"`**: A tighter hole meant for the threads to bite into the material. The hole diameter is equal to the root (minor) diameter of the thread (e.g., ~3.3mm for an M4).
3.  **`fit="interference"`**: An interference fit (slightly under the major diameter) for press-in applications.
4.  **`fit="threaded"`**: A phase-registered 3D internal helical thread bore cutter (plus matching counterbore/countersink head recess on headed screws) sized from `profile.free.radial` via `ScrewThread.to_cutter()`. Requires `pitch` (auto-populated by `from_size()`).

### Examples

```python
import build123d as bd
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.screws import MetricMachineScrew

# 1. We have a 10mm thick plate wrapped as a backend-neutral Solid (top at Z=0)
plate = Solid.from_native(
    bd.Box(20, 20, 10, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))
)

# 2. We want to put an M3 socket cap screw through it
m3_screw = MetricMachineScrew.from_size("M3", length=15, head_type="socket")

# 3. Generate a clearance cutter (loose fit, includes the counterbore for the socket head)
cutter = m3_screw.to_cutter(fit="clearance")

# 4. Subtract the cutter from the plate
plate_with_hole = plate.cut(cutter)
```

### Material-Specific Print Clearances via ToleranceProfile

For parts intended to be 3D printed, different materials shrink or bridge differently, resulting in undersized holes (especially in PETG or ASA).

`to_cutter()` accepts a `profile: ProfileSpec = None` keyword that carries the radial and axial allowances together. Pass a named profile from `print_profiles.json` (e.g. `"petg"`), a `ToleranceProfile` instance, or omit it (`None`, the default) to resolve the active `PRINT_PROFILE` env var / `"fdm_standard"` via `resolve_profile()`. The profile's `free.radial` slot drives shaft inflation and `free.axial` drives the head recess depth — no separate `radial_allowance` / `head_recess_depth` floats are required.

```python
import build123d as bd
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.screws import MetricMachineScrew
from vibe_cading.print_settings import ProfileSpec, resolve_profile

class MyPlate:
    def __init__(self, profile: ProfileSpec = None) -> None:
        # 1. Resolve the tolerance profile (ToleranceProfile | str | None).
        #    The profile encapsulates all radial / axial allowances; no need
        #    to thread individual floats through call sites.
        self.profile = resolve_profile(profile)

    def _build(self) -> Solid:
        screw = MetricMachineScrew.from_size("M3", length=12, head_type="flat")

        # 2. Pass the profile straight to to_cutter() (returns Solid).
        cutter = screw.to_cutter(profile=self.profile, fit="clearance")
        plate = Solid.from_native(bd.Box(20, 20, 6))
        return plate.cut(cutter)
```

For a one-off override, construct a `ToleranceProfile` directly:

```python
from vibe_cading.print_settings import ToleranceProfile, FitGrade

snug = ToleranceProfile(
    name="snug",
    process="fdm",
    free=FitGrade(radial=0.05, axial=0.05),
    slip=FitGrade(radial=0.02, axial=0.0),
    press=FitGrade(radial=-0.02, axial=0.0),
)
cutter = screw.to_cutter(profile=snug, fit="clearance")
```
