# Structural Integrity — build123d adapter

Maps the tool-neutral rules ([`../rules.md`](../rules.md)) and checks
([`../verification.md`](../verification.md)) to `build123d` (`>=0.12,<1.0`) and
pure-OCP idioms in vibe-cading. It adds no rules. Paths and classes below were
verified on disk; in another `build123d` codebase, use the idiom and skip the repo
pointer.

Reference `build123d` model in this repo:
[`CableClip`](../../../../../vibe_cading/mechanical/enclosures/cable_clip.py).

## Boundary, lazy imports & topology assertions

- Import `build123d` **lazily** inside `_build()` / `to_cutter()` (never at module
  top), raising an actionable `ImportError` mentioning
  `pip install 'build123d>=0.12,<1.0'` so pure-math sizing and metadata checks run
  with zero kernel installed.
- Derive clearances from `vibe_cading.print_settings.resolve_profile(profile)`
  (`prof.free` / `prof.slip` / `prof.press`).
- Wrap the `BuildPart` / `Part` / `Shape` at the public boundary with
  [`Solid.from_native()`](../../../../../vibe_cading/geometry/solid.py), read exact
  bounds via [`BBox`](../../../../../vibe_cading/geometry/bbox.py), and assert
  single-solid topology on monolithic parts:

```python
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile


class LoadedBracket:
    def __init__(self, wall: float = 3.6, height: float = 16.0, profile: ProfileSpec = None) -> None:
        self.wall = wall
        self.height = height
        self._profile: ProfileSpec = profile

    @property
    def solid(self) -> Solid:
        return self._build()

    def _build(self) -> Solid:
        try:
            import build123d as bd
        except ImportError as exc:
            raise ImportError(
                "LoadedBracket requires the optional 'build123d' backend. "
                "Install it with: pip install 'build123d>=0.12,<1.0'"
            ) from exc

        prof = resolve_profile(self._profile)
        r_hole = 3.2 / 2.0 + prof.free.radial

        # Extrude along +Z so bending fibers and 2D root fillet lie in XY (ST1, ST2).
        with bd.BuildSketch(bd.Plane.XY) as sk:
            bd.Polygon(
                [(0, 0), (24, 0), (24, self.wall), (self.wall, self.wall), (self.wall, 20), (0, 20)],
                align=None,
            )
            root_verts = [
                v
                for v in sk.vertices()
                if abs(v.X - self.wall) < 1e-3 and abs(v.Y - self.wall) < 1e-3
            ]
            if root_verts:
                bd.fillet(root_verts, radius=min(self.wall * 0.5, 2.0))

        with bd.BuildPart() as bp:
            bd.extrude(sk.sketch, amount=self.height)
            # Through-hole along Y placed so +X and ±Z ligaments pass ST4
            # (even for an OH3 teardrop apex). Mirrors CableClip.to_cutter().
            with bd.Locations(
                bd.Location((16.0, self.wall / 2.0, self.height / 2.0), (90.0, 0.0, 0.0))
            ):
                bd.Cylinder(radius=r_hole, height=self.wall + 2.0, mode=bd.Mode.SUBTRACT)

        result = Solid.from_native(bp)
        assert result.solid_count == 1, f"Expected 1 solid, got {result.solid_count}"
        return result
```

Note on cross-backend interop: `Solid` wraps the shared OCCT `TopoDS_Shape`, so
`solid.cut(other)` and `solid.intersect(other)` work zero-copy even across
`build123d` and CadQuery solids.

## Print frame (`ST1`, `SC5`)

Rotate into the print frame (`+Z` build, `Z = 0` bed) via `Solid` (exact
`BRepBndLib.AddOptimal_s` bounds):

```python
printable = part.solid.rotate("X", 90.0)
bb = printable.bounding_box()          # BBox(xmin, ymin, zmin, xmax, ymax, zmax)
printable = printable.translate((0.0, 0.0, -bb.zmin))
```

In a standalone `build123d` script, apply `part.moved(bd.Location(...))` and
assert `abs(part.bounding_box().min.Z) < 1e-6`.

## Rule idioms

| Rule | `build123d` idiom |
|---|---|
| `ST2`, `ST9` — internal fillets | Inside `BuildSketch`, select targeted `sk.vertices()` and call `bd.fillet(verts, radius=r)` before `bd.extrude(...)` (mirrors `CableClip`'s re-entrant stem fillets). For 3D fillets, filter `bp.edges().filter_by(bd.Axis.Z)` down to the stressed internal edges before `bd.fillet()`. Never fillet bed edges (chamfer per `dfam-fdm` `B2`). |
| `ST3` — snap-fits / flexing arms | Extrude the flexing 2D profile (with tapered beam edges and root fillets) along `+Z` so perimeter loops wrap continuously around the bending plane in XY (mirrors `CableClip`). |
| `ST4` — fastener holes & teardrops | Use `bd.Hole(radius=r_hole)` where `r_hole = nominal_d / 2 + prof.free.radial`. On `bd.Plane.XZ` for horizontal bores along `+Y`, note `Plane.XZ` normal points in **`-Y`** so extruding into `+Y` uses a negative `amount`; measure the `+Z` edge ligament from the teardrop apex (`r_hole * sqrt(2)`). |
| `ST5` — inserts & captive nuts | For zero-CadQuery `build123d` builds, model insert bores with `bd.Hole(radius=r_insert, depth=depth)` using vendor dimensions, and captive hex pockets with `bd.RegularPolygon(radius=af_tol / math.sqrt(3), side_count=6)` (`af_tol = nominal_af + 2 * prof.free.radial`) extruded with `mode=bd.Mode.SUBTRACT`. (In dual-backend environments only, CadQuery-backed `HeatSetInsert` / `MetricHexNut` cutters can also be subtracted via `Solid.cut()`.) |
| `ST6`, `ST7` — wall/boss sizing | Derive dimensions from named constants (`E_LINE`, `WALL_LOOPS`, `t_wall = 2 * WALL_LOOPS * E_LINE`), keeping pure-math dimension checks in `__init__` (as `CableClip` validates `wall_thickness`, `flange_length`, and `width` before any kernel import). |

## Check idioms (`SC1`–`SC5`)

All vibe-cading pure-OCP tools below run with **zero `cadquery` dependency**
directly on `Solid` (or exported `.step` files). `dfam_check.py`
([`dfam_check.py`](../../../../../vibe_cading/tools/dfam_check.py)) checks
DfAM-FDM printability (`topology`, `C1`–`C5` incl. `C3b`), **not** `SC1`–`SC5`.

### `SC1` — Cross-section sweep & geometry inspection

```bash
python3 vibe_cading/tools/section_slicer.py tmp/part.step --axis Z --sweep 2 --out tmp/sections --report
python3 vibe_cading/tools/section_slicer.py tmp/part.step --axis X --at 2.0 5.0 10.0 --out tmp/sections --report
```

Or in-memory (no `cadquery` needed):

```python
from pathlib import Path
from vibe_cading.tools.section_slicer import slice_solid

res = slice_solid(part.solid, "X", [2.0, 5.0, 10.0], Path("tmp/sections"), "part", report=True)
```

`section_slicer.py` writes SVG profiles and edge-geometry tables (circles, lines,
ellipses) — it does **not** compute `I_x`, `I_y`, `Z`, or open-vs-closed torsion
`J`. For quantitative section-modulus probes, run a `tmp/` script that cuts
planes via `OCP.BRepAlgoAPI.BRepAlgoAPI_Section` on `part.solid.to_ocp()` (or
`part.wrapped` in standalone `build123d`) and evaluates `GProp_GProps` via
`BRepGProp.SurfaceProperties_s`. Use
[`face_distances.py`](../../../../../vibe_cading/tools/face_distances.py)
(`find_face_distances(step_path, axis_filter="Z")`) for parallel planar wall
thicknesses.

### `SC2` — Concave edge / stress-riser audit

Walk `part.solid.to_ocp()` via `OCP.TopExp.TopExp.MapShapesAndAncestors_s` to pair
each edge with its two adjacent faces and flag concave dihedral angles (`< 180°`)
with `r = 0` or `r / t` below the `ST2` floor. Inspect curved fillet/boss surfaces
via [`face_catalog.py`](../../../../../vibe_cading/tools/face_catalog.py)
(`catalog_faces_from_solid(part.solid)`).

### `SC3` — Cantilever deflection & root measurement

Measure built root thickness `t` and free length `L` from `BBox` and
`section_slicer.py` slices at the root tangent rather than trusting constructor
inputs alone. Evaluate the `ST3` equations in a `tmp/` check script starting with
the positive controls (`L = 10` fails, `L = 20` passes at `t = 2.0`, `y = 1.0`,
`eps_allow = 0.015`).

### `SC4` — Fasteners, holes & boss walls

Enumerate round holes and bosses via
[`hole_finder.py`](../../../../../vibe_cading/tools/hole_finder.py) (zero
`cadquery` dependency):

```bash
python3 vibe_cading/tools/hole_finder.py tmp/part.step --type holes
python3 vibe_cading/tools/hole_finder.py tmp/part.step --type bosses
```

Or in-memory:

```python
from vibe_cading.tools.hole_finder import find_cylindrical_features_from_solid

holes = find_cylindrical_features_from_solid(part.solid, min_area=0.1, min_arc_deg=175.0)
```

Remember `hole_finder.py` detects **round** cylindrical faces only — inspect hex
pockets, slots, and horizontal teardrop `+Z` apexes (`r * sqrt(2)`) via
`section_slicer.py` or `face_catalog.py`. Measure edge ligaments against exact
boundary planes / `part.solid.bounding_box()`.

### `SC5` — Topology & kinematic interlock check

Check monolithic contiguity with
[`check_topology.py`](../../../../../vibe_cading/tools/check_topology.py)
(`check_solid("LoadedBracket", part.solid)`) or `assert part.solid.solid_count == 1`.
Evaluate seated vs. displaced mechanical engagement using `Solid.intersect()`
(or `(part_a & part_b).volume` in standalone `build123d`):

```python
seated_vol = male.intersect(female).volume
assert seated_vol < 1e-6, f"Unexpected seated interference: {seated_vol:.4f} mm³"

peak_vol = max(
    male.translate((0.0, 0.0, dz)).intersect(female).volume
    for dz in (0.5, 1.0, 1.5, 2.0)
)
assert peak_vol > 0.0, "No mechanical engagement along release/load path"
```

Always confirm a deliberately overlapping control pair reports `> 0.0` first.
See [`cadquery.md`](cadquery.md) for the matching CadQuery idioms.
