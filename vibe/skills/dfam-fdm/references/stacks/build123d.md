# DfAM-FDM — build123d adapter

Maps the tool-neutral rules ([`../rules.md`](../rules.md)) and checks
([`../verification.md`](../verification.md)) to `build123d` (`>=0.12,<1.0`)
idioms. It adds no rules. Paths and classes below are vibe-cading's; in another
`build123d` codebase, use the idiom and skip the pointer.

In vibe-cading, [`dfam_check.py`](../../../../../vibe_cading/tools/dfam_check.py)
and the `inspect_model` MCP tool are pure-OCP and run with zero `cadquery`
dependency — run them directly rather than re-implementing C1–C5 in `tmp/`:

```bash
python3 vibe_cading/tools/dfam_check.py <module.path.ClassName> --json
python3 vibe_cading/tools/dfam_check.py <path.step> --rotate 90 0 0 --json
```

Reference implementation in this repo:
[`CableClip`](../../../../../vibe_cading/mechanical/enclosures/cable_clip.py).

## Boundary & lazy-import conventions (vibe-cading)

- Import `build123d` **lazily** inside `_build()` / `to_cutter()` (never at
  module top), with an actionable `ImportError` mentioning
  `pip install 'build123d>=0.12,<1.0'` so pure-math validation and metadata
  inspection run without the kernel installed.
- Wrap the built `BuildPart` / `Part` / `Shape` at the public boundary and
  assert single-solid topology on monolithic parts:

```python
from vibe_cading.geometry import Solid

result = Solid.from_native(bp)
assert result.solid_count == 1, f"Expected 1 solid, got {result.solid_count}"
return result
```

- Cross-backend interop is zero-copy through `Solid` (shared OCCT
  `TopoDS_Shape`): `solid.cut(other_solid)` works directly even when one solid
  came from `build123d` and the other from CadQuery, and `solid.to_build123d()`
  returns a native `build123d.Shape` when needed inside a `BuildPart`.

## Print frame

In vibe-cading, parts already sit on `Z = 0` when their primary datum is the
print bed. When the part's datum is something else (a rotation axis or mating
face), transform into the print frame via `Solid` (exact `BRepBndLib.AddOptimal_s`
bounds):

```python
printable = part.solid.rotate("X", 90)
bb = printable.bounding_box()
printable = printable.translate((0, 0, -bb.zmin))
```

In a standalone `build123d` script, rotate/shift the `Part` via
`part.moved(bd.Location(...))` and verify `abs(part.bounding_box().min.Z) < 1e-6`.

## Rule idioms

| Rule | `build123d` idiom |
|---|---|
| B1, B2 — bed edges | Select `Z = 0` edges explicitly (`[e for e in bp.part.edges() if abs(e.bounding_box().min.Z) < 1e-4 and abs(e.bounding_box().max.Z) < 1e-4]`) and apply `bd.chamfer(bed_edges, length=c)`, never `bd.fillet()` |
| OH2 — other downward edges | Filter downward faces by normal (`f.normal_at().Z < -math.sin(math.radians(theta_max))`, excluding the bed face) and chamfer their edges; a horizontal ceiling is an OH4 bridge, not fixed by edge chamfers |
| OH3 — horizontal hole | Sketch `bd.Circle(r)` + 45° `bd.Polygon(...)` apex along `+Z` on `bd.Plane.XZ` (see snippet below — note `Plane.XZ` normal is **`-Y`**, so extruding in `+Y` uses negative `amount`) |
| OH5 (a) — sacrificial membrane | Inside `BuildPart`, place a `bd.Cylinder(radius=r_cbore, height=h, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))` at `Z = z_step` (or centered at `Z = z_step + h / 2`) spanning `[z_step, z_step + h]` with `mode=bd.Mode.ADD` (sized to the toleranced counterbore diameter, not the narrow bore) |
| M1, M2 — sizes in `e` / `h` | Derive dimensions from named constants (`WALL = 3 * 0.45`, Z heights as multiples of `h`), not bare literals |
| F1 — fits | `vibe_cading.print_settings.resolve_profile(profile)` (`ProfileSpec`) → `prof.free` / `.slip` / `.press`; apply two-tier precedence (`resolve_profile(self._profile if profile is None else profile)`) in `.to_cutter()` |
| F4 — fastener & metal-to-plastic bores | Fastener clearance bores: prefer `ClearanceHole(METRIC_SIZES[size]["clearance"], ..., profile=prof)` or `MetricMachineScrew.from_size(...).to_cutter(profile=prof)` / `ImperialMachineScrew.from_size(...).to_cutter(profile=prof)`; use the tighter `METRIC_SIZES[size]["major"] / 2 + prof.free.radial` (imperial: `IMPERIAL_SIZES[size]["major_dia"] / 2 + prof.free.radial`) only for compact hub bores clearing thread major OD, never bare literals. Metal-to-plastic press/self-broaching bores: `hardware_od / 2 + prof.press.radial` on a profile user-calibrated for the target printer and material (`calibrate.py`, not a shipped starting-point profile), or a compact, labeled multi-bore fit-test coupon (`_b123d_utils.engraved_labels_b123d` — see [`cad-pitfalls.md`](../../../../references/cad-pitfalls.md) *Parameter Sweeps and Test Fits*) |
| H1 — heat-set inserts | `vibe_cading.mechanical.inserts.HeatSetInsert(...).to_cutter()` subtracted via `Solid.cut()`, or native `bd.Hole(radius=r_insert, depth=depth)` using vendor dimensions |
| H2 — captive nuts | `vibe_cading.mechanical.nuts.MetricHexNut(...).to_cutter(profile=prof, fit="captive")` subtracted via `Solid.cut()`, or native `BuildSketch` with `bd.RegularPolygon(radius=af_tol / math.sqrt(3), side_count=6)` extruded with `mode=bd.Mode.SUBTRACT` |
| S3 — XY corner fillets | Prefer 2D `bd.fillet(reentrant_verts, radius=r)` on targeted `sk.vertices()` inside `BuildSketch` before `bd.extrude` (cleaner and more robust than 3D edge fillets); for 3D edges, narrow `bp.edges().filter_by(bd.Axis.Z)` to the stressed internal edges before `bd.fillet()` |

### Horizontal teardrop bore (`OH3`)

```python
import math
import build123d as bd


def subtract_horizontal_teardrop(
    *,
    x: float,
    z_center: float,
    r: float,
    y_span: float,
    overcut: float = 1.0,
) -> None:
    """Cut a horizontal 45-degree teardrop bore along +Y (apex toward +Z).

    Must be called inside an active ``with bd.BuildPart():`` context.
    ``r`` is the already-toleranced radius: ``nominal_d / 2 + prof.free.radial``.
    ``Plane.XZ`` has local X = +X, local Y = +Z, normal = -Y; offsetting by
    ``+overcut`` starts at Y = -overcut, and extruding by ``-(y_span + 2 * overcut)``
    sweeps cleanly through ``[0, y_span]``.
    """
    s45 = r / math.sqrt(2.0)
    z_apex = z_center + r * math.sqrt(2.0)
    with bd.BuildSketch(bd.Plane.XZ.offset(overcut)) as hole_sk:
        with bd.Locations((x, z_center)):
            bd.Circle(r)
        bd.Polygon(
            [
                (x - s45, z_center + s45),
                (x, z_apex),
                (x + s45, z_center + s45),
                (x, z_center),
            ],
            align=None,
        )
    bd.extrude(hole_sk.sketch, amount=-(y_span + 2.0 * overcut), mode=bd.Mode.SUBTRACT)
```

Control: C1 on a flange cut with `subtract_horizontal_teardrop` reports
`0.0 mm²` overhang; the same flange cut with a plain horizontal `bd.Cylinder`
reports nonzero overhang at the bore crown.

### Through-hole seam parity note

When comparing cross-backend HLR SVGs against CadQuery `.hole()`, `bd.Hole(radius=r)`
inside `BuildPart` produces the same OCCT cylinder seam orientation as CadQuery
(exact byte-for-byte HLR SVG parity), whereas `bd.Box - bd.Cylinder` rotates the
cylinder seam.

## Check idioms

- **C1–C5 (overhangs, bridges, wall thickness, small holes, layer grid, floating islands):**
  In vibe-cading, run `python3 vibe_cading/tools/dfam_check.py <module.path.ClassName> --json`
  (add `--strict-grid` when enforcing M2 strictly). Because `dfam_check.py` operates
  on `Solid.to_ocp()` (`OCP.TopoDS_Shape`), every check and positive control in
  [`cadquery.md`](cadquery.md) applies identically with zero `cadquery` installed.
  In a standalone `build123d` codebase without vibe-cading, `part.wrapped` exposes
  the same underlying OCCT `TopoDS_Shape` for `BRepBndLib.AddOptimal_s`,
  `IntCurvesFace_ShapeIntersector`, and `BRepClass3d_SolidClassifier`.
- **C6 — fits (kinematic evidence):** On `Solid`, compute `a.intersect(b).volume`
  seated (expect ≈ 0) and displaced along the retention/removal axis (expect > 0),
  starting with a deliberately overlapping positive control (e.g.
  `tests/test_build123d_pilot.py`). In standalone `build123d`, `(part_a & part_b).volume`
  gives the intersection volume.
