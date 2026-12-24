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

In vibe-cading, [`structural_check.py`](../../../../../vibe_cading/tools/structural_check.py)
and the opt-in `"structural"` check in MCP `inspect_model` are pure-OCP and run
with **zero `cadquery` dependency** directly on `Solid` (or exported `.step`
files) — run them directly rather than re-implementing `SC1`–`SC5` in `tmp/`:

```bash
python3 vibe_cading/tools/structural_check.py <module.path.ClassName> --json
python3 vibe_cading/tools/structural_check.py <path.step> --axes X Y Z --load-axis 0 0 1 --rotate 90 0 0 --json
```

Or in-memory:

```python
from vibe_cading.tools.structural_check import (
    check_cantilever_strain,
    check_concave_edges,
    check_cross_sections,
    check_fastener_margins,
    check_interlock,
    check_load_axis,
    run_structural_check,
)

report = run_structural_check(part.solid, axis="X", moment_nmm=1200.0)
```

`dfam_check.py` ([`dfam_check.py`](../../../../../vibe_cading/tools/dfam_check.py))
checks DfAM-FDM printability (`topology`, `C1`–`C5` incl. `C3b`), while
`structural_check.py` automates the geometric and analytical `SC1`–`SC5` probes
(automatically reading `ManufacturingIntent.tolerances.process` and
`structural.load_cases` when declared; `ST4` fastener stress/provenance audits,
quantitative `SC5` projected inter-layer stress, and `ST12` deviation records
remain explicit design-review items). Low-level companion tools and standalone
`build123d` idioms follow below.

### `SC1` — Cross-section sweep & geometry inspection

Run `check_cross_sections(part.solid, axis="X", step=2.0)` (or
`structural_check.py <target> --checks sc1 --axes X Y Z --json`) for exact 2D
planar area, centroid, 2D inertia tensor, principal moments, elastic section
modulus `Z_min`, minimum continuous ligament, closed-vs-open torsion
classification (`2 * A_m * t` vs. open Saint-Venant `J`), and anisotropic FDM
stress checks. For visual SVG section overlays, pair with
[`section_slicer.py`](../../../../../vibe_cading/tools/section_slicer.py) and
[`face_distances.py`](../../../../../vibe_cading/tools/face_distances.py):

```bash
python3 vibe_cading/tools/section_slicer.py tmp/part.step --axis Z --sweep 2 --out tmp/sections --report
python3 vibe_cading/tools/section_slicer.py tmp/part.step --axis X --at 2.0 5.0 10.0 --out tmp/sections --report
```

In a standalone `build123d` codebase without vibe-cading, intersect `part.wrapped`
with a planar face via `OCP.BRepAlgoAPI.BRepAlgoAPI_Common` and evaluate
`GProp_GProps` via `BRepGProp.SurfaceProperties_s`.

### `SC2` — Concave edge / stress-riser audit

Run `check_concave_edges(part.solid, min_r_over_t=0.25)` (or
`structural_check.py <target> --checks sc2 --json`), which walks
`TopExp.MapShapesAndAncestors_s` to detect sharp re-entrant edges (`r = 0`),
concave cylindrical/toroidal fillets (`r > 0`), and local governing wall
thickness `t` via adjacent-face rays (with optional `exclude_downward_chamfers`
for `OH2`/`B2` bevels; full `180°` semicircular U-groove bottoms are skipped by
the `< 175°` hole filter). Inspect individual surfaces with
[`face_catalog.py`](../../../../../vibe_cading/tools/face_catalog.py)
(`catalog_faces_from_solid(part.solid)`).

### `SC3` — Cantilever deflection & root measurement

Run `check_cantilever_strain(length_mm=..., thickness_mm=..., deflection_mm=..., profile="uniform", shape_or_wp=part.solid, root_point=..., bend_normal=...)`
to evaluate all four `ST3` beam profiles, verify print-frame arm orientation
against `+Z`, and measure actual built root thickness `t` directly via B-Rep
rays (catching silent thinning from downstream cuts or chamfers).

### `SC4` — Fasteners, holes & boss walls

Run `check_fastener_margins(part.solid)` (or
`structural_check.py <target> --checks sc4 --json`), which combines
[`hole_finder.py`](../../../../../vibe_cading/tools/hole_finder.py) with
horizontal teardrop `+Z` apex detection (`r * sqrt(2)`), regular hex-nut pocket
vertex detection (unchamfered planar entry wires up to `30 mm` circumdiameter),
radial outward edge-ligament rays (`L_s`, `e_d`), hole-to-hole pitch (`p`), and
coaxial boss radial wall checks (`w_boss`; `min_boss_wall_ratio` scales
`ID_bore`, so raise it explicitly when auditing heat-set insert bosses against
`OD_insert`).

### `SC5` — Load-axis orientation & kinematic interlock check

Run `check_load_axis(...)` (or pass `--load-axis X Y Z` / declare
`ManufacturingIntent.structural.load_cases`) to verify print-frame load angles
against `+Z`, and `check_interlock(male, female, release_axis=..., max_travel_mm=...)`
to verify `≈ 0` seated interference and `> 0` peak interference along the
release/load-transfer path. Verify monolithic contiguity with
[`check_topology.py`](../../../../../vibe_cading/tools/check_topology.py)
(`check_solid("LoadedBracket", part.solid)`) or `assert part.solid.solid_count == 1`.

Always confirm a deliberately failing positive control reports a failure first.
See [`cadquery.md`](cadquery.md) for the matching CadQuery idioms.
