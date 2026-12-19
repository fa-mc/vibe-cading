# Structural Integrity — CadQuery adapter

Maps the tool-neutral rules ([`../rules.md`](../rules.md)) and checks
([`../verification.md`](../verification.md)) to CadQuery and pure-OCP idioms in
vibe-cading. It adds no rules. Paths and classes below were verified on disk; in
another CadQuery codebase, use the idiom and skip the repo pointer.

## Boundary, lazy imports & topology assertions

New and backend-isolated modules keep `cadquery` imports **lazy** inside `_build()`
or `to_cutter()` (never at module top) so metadata checks and pure-math sizing
run without the kernel loaded. Return the immutable backend-neutral
[`Solid`](../../../../../vibe_cading/geometry/solid.py) handle, read exact bounds
via [`BBox`](../../../../../vibe_cading/geometry/bbox.py), and assert single-solid
topology on monolithic parts:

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
        import cadquery as cq

        prof = resolve_profile(self._profile)
        # Derive all hole/slot clearances from prof.free / prof.slip / prof.press.
        r_hole = 3.2 / 2.0 + prof.free.radial

        # Extrude along +Z so bending fibers and root fillet lie in XY (ST1, ST2).
        wp = (
            cq.Workplane("XY")
            .polyline([(0, 0), (24, 0), (24, self.wall), (self.wall, self.wall), (self.wall, 20), (0, 20)])
            .close()
            .extrude(self.height)
        )
        # Target only the single internal root edge via BoxSelector (not outer/bed edges).
        eps = 0.1
        root_sel = cq.selectors.BoxSelector(
            (self.wall - eps, self.wall - eps, -eps),
            (self.wall + eps, self.wall + eps, self.height + eps),
        )
        wp = wp.edges(root_sel).fillet(min(self.wall * 0.5, 2.0))
        # Through-hole along Y using profile-derived radius (symmetric XZ extrude).
        # Placed at (X=16, Z=8) so +X and ±Z ligaments pass ST4 even for a teardrop apex.
        # For overhang-free FDM bores along Y, substitute TeardropHole(...).to_cutter(profile=prof).rotate("X", 90) (dfam-fdm OH3).
        bore = (
            cq.Workplane("XZ", origin=(16.0, self.wall / 2.0, self.height / 2.0))
            .circle(r_hole)
            .extrude(self.wall / 2.0 + 1.0, both=True)
        )
        wp = wp.cut(bore)

        result = Solid.from_native(wp)
        assert result.solid_count == 1, f"Expected 1 solid, got {result.solid_count}"
        return result
```

Note: legacy CadQuery helpers (`ClearanceHole` / `CounterboreHole` in
[`holes.py`](../../../../../vibe_cading/mechanical/holes.py),
[`HeatSetInsert`](../../../../../vibe_cading/mechanical/inserts.py),
[`MetricHexNut`](../../../../../vibe_cading/mechanical/nuts/metric.py)) import
`cadquery` at module top and return `Solid` from `.to_cutter(profile=...)`. In
[`CantileverSnapFit`](../../../../../vibe_cading/mechanical/joints/snap_fit.py)
and [`DovetailJoint`](../../../../../vibe_cading/mechanical/joints/dovetail.py),
`clearance` is currently a constructor argument rather than `ToleranceProfile`-resolved;
pass a `ToleranceProfile`-derived value when using them in new designs.

## Print frame (`ST1`, `SC5`)

Transform into the print frame (`+Z` build, `Z = 0` bed) through `Solid` before
measuring load-axis angles or running checks (`bounding_box()` uses exact
`BRepBndLib.AddOptimal_s` bounds):

```python
printable = part.solid.rotate("X", 90.0)
bb = printable.bounding_box()          # BBox(xmin, ymin, zmin, xmax, ymax, zmax)
printable = printable.translate((0.0, 0.0, -bb.zmin))
```

Note that `CantileverSnapFit.male()` builds the cantilever beam extending along
`+Z` by default; rotate the returned `Solid` into XY before unioning or checking
a flexing snap arm per `ST1` and `ST3`.

## Rule idioms

| Rule | CadQuery / vibe-cading idiom |
|---|---|
| `ST2`, `ST9` — internal fillets | Filter vertical stressed edges specifically with `cq.selectors.BoxSelector` or `.edges("\|Z").filter(...)` before `.fillet(r)`; avoid unfiltered `.edges("\|Z").fillet(r)`, which rounds outer corners and can break mating datums. Prefer 2D rounded corners / obround slot cutters (box + half-cylinder union, as in `vibe_cading/lego_adapters/axle_hex_hub/compression_collet.py`) over fragile post-cut concave `.fillet()`. |
| `ST4` — fastener holes | Subtract `ClearanceHole(...).to_cutter(profile=prof)` or `CounterboreHole(...).to_cutter(profile=prof)` (`vibe_cading.mechanical.holes`) so `free.radial` / `free.axial` come from `ToleranceProfile`. For horizontal bores along Y, call `TeardropHole(...).to_cutter(profile=prof).rotate("X", 90)` (apex at `+Z`, since `TeardropHole` extrudes along `-Z` with apex along `+Y`) and measure `+Z` ligament from the apex (`r * sqrt(2)`). |
| `ST5` — inserts & nuts | Subtract `HeatSetInsert.voron("M3").to_cutter(profile=prof)` (`vibe_cading.mechanical.inserts`) or `MetricHexNut.from_size("M3").to_cutter(profile=prof, fit="captive")` (`vibe_cading.mechanical.nuts.metric`). |
| `ST6`, `ST7` — wall/boss sizing | Derive dimensions from named constants (`E_LINE`, `WALL_LOOPS`, `t_wall = 2 * WALL_LOOPS * E_LINE`), not bare literals. |
| `ST10` — interlocks | Compose separate part classes returning `Solid`; use `DovetailJoint` / `CantileverSnapFit` or bolted hardware with locating shoulders/pins. |

## Check idioms (`SC1`–`SC5`)

`dfam_check.py` ([`dfam_check.py`](../../../../../vibe_cading/tools/dfam_check.py))
verifies DfAM-FDM printability (`topology`, `C1`–`C5` incl. `C3b`); it does **not** implement
`SC1`–`SC5`. Combine the existing repo inspection CLIs below with targeted `tmp/`
probes written against `Solid` / OCCT (never inline shell scripts).

### `SC1` — Cross-section sweep & geometry inspection

Slice along the load axis via
[`section_slicer.py`](../../../../../vibe_cading/tools/section_slicer.py) (pure-OCP;
works on STEP files and in-memory `Solid`s):

```bash
python3 vibe_cading/tools/section_slicer.py tmp/part.step --axis Z --sweep 2 --out tmp/sections --report
python3 vibe_cading/tools/section_slicer.py tmp/part.step --axis X --at 2.0 5.0 10.0 --out tmp/sections --report
```

Programmatically:

```python
from pathlib import Path
from vibe_cading.tools.section_slicer import slice_solid

res = slice_solid(part.solid, "X", [2.0, 5.0, 10.0], Path("tmp/sections"), "part", report=True)
```

`section_slicer.py` outputs SVG profiles and edge-geometry tables (circles, lines,
ellipses) — it does **not** compute `I_x`, `I_y`, `Z`, or open-vs-closed loop
torsion `J`. Inspect the worst SVG slices directly, and when quantitative area
moments are required, run a `tmp/` probe that cuts planar sections with
`OCP.BRepAlgoAPI.BRepAlgoAPI_Section`, builds closed faces from the resulting
wires, and evaluates `BRepGProp.SurfaceProperties_s` (`GProp_GProps` principal
moments `PrincipalProperties()`). Pair with
[`face_distances.py`](../../../../../vibe_cading/tools/face_distances.py)
(`find_face_distances(step_path, axis_filter="Z")`) for quick parallel-wall
thickness checks.

### `SC2` — Concave edge / stress-riser audit

Walk `part.solid.to_ocp()` directly (or `shape.wrapped` if starting from a
CadQuery wrapper via `shape = part.solid.to_cadquery().val()`) and inspect
adjacent face pairs sharing an edge (`OCP.TopExp.TopExp.MapShapesAndAncestors_s`),
classifying edges where the two face outward normals fold inward (concave
dihedral `< 180°`). Inspect curved transition radii via
[`face_catalog.py`](../../../../../vibe_cading/tools/face_catalog.py)
(`catalog_faces_from_solid(part.solid)` reports `Cylinder`, `Torus`, `Plane`,
areas, and bounding boxes). Remember to exclude unstressed cosmetic edges and
recorded `OH2`/`B2` chamfers.

### `SC3` — Cantilever deflection & root measurement

Measure actual built root thickness `t` and free length `L` from `BBox` and
`section_slicer.py` slices at the root tangent (never assume input parameters
survived downstream boolean cuts intact). Evaluate the `ST3` strain formulas in
a `tmp/` verification script after confirming the positive controls (`L = 10`
fails, `L = 20` passes at `t = 2.0`, `y = 1.0`, `eps_allow = 0.015`).

### `SC4` — Fasteners, holes & boss walls

Enumerate cylindrical holes and bosses directly via
[`hole_finder.py`](../../../../../vibe_cading/tools/hole_finder.py):

```bash
python3 vibe_cading/tools/hole_finder.py tmp/part.step --type holes
python3 vibe_cading/tools/hole_finder.py tmp/part.step --type bosses
```

Or in-memory:

```python
from vibe_cading.tools.hole_finder import find_cylindrical_features_from_solid

holes = find_cylindrical_features_from_solid(part.solid, min_area=0.1, min_arc_deg=175.0)
```

Note that `hole_finder.py` detects **round** cylindrical faces only — inspect
hex-nut pockets, slotted holes, and horizontal teardrop `+Z` apexes (`r * sqrt(2)`)
explicitly via `section_slicer.py` or `face_catalog.py`. Compare hole radii and
centers against `part.solid.bounding_box()` (or exact local boundary faces) to
compute `L_s`, `e_d`, pitch `p`, and boss wall `w_boss`.

### `SC5` — Topology & kinematic interlock check

Verify monolithic contiguity with
[`check_topology.py`](../../../../../vibe_cading/tools/check_topology.py)
(`check_solid("LoadedBracket", part.solid)`) or `assert part.solid.solid_count == 1`.
For multi-part mechanical interlocks and snap-fits, check intersection volumes
directly through `Solid` (zero-copy OCCT interop with `build123d` parts too):

```python
seated_vol = male.intersect(female).volume
assert seated_vol < 1e-6, f"Unexpected seated interference: {seated_vol:.4f} mm³"

# Displace incrementally along the removal/load-transfer axis (example: +Z)
peak_vol = max(
    male.translate((0.0, 0.0, dz)).intersect(female).volume
    for dz in (0.5, 1.0, 1.5, 2.0)
)
assert peak_vol > 0.0, "No mechanical engagement along release/load path"
```

Always confirm a deliberately overlapping pair reports `> 0.0` before trusting
`seated_vol < 1e-6`. See [`build123d.md`](build123d.md) for the matching
`build123d` idioms.
