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

In vibe-cading, [`structural_check.py`](../../../../../vibe_cading/tools/structural_check.py)
and the opt-in `"structural"` check in MCP `inspect_model` automate `SC1`–`SC5`
directly against exact pure-OCP B-Rep geometry (accepting `Solid`, CadQuery
`Workplane`/`Shape`, or `.step` files):

```bash
python3 vibe_cading/tools/structural_check.py <module.path.ClassName> --json
python3 vibe_cading/tools/structural_check.py <path.step> --axes X Y Z --load-axis 0 0 1 --rotate 90 0 0 --json
```

`dfam_check.py` ([`dfam_check.py`](../../../../../vibe_cading/tools/dfam_check.py))
verifies DfAM-FDM printability (`topology`, `C1`–`C5` incl. `C3b`), while
`structural_check.py` runs the geometric and analytical `SC1`–`SC5` checks
(`run_structural_check`, `check_cross_sections`, `check_concave_edges`,
`check_cantilever_strain`, `check_fastener_margins`, `check_load_axis`,
`check_interlock`; `ST4` fastener stress/provenance audits, quantitative `SC5`
projected inter-layer stress, and `ST12` deviation records remain explicit
review items). Companion inspection CLIs and standalone CadQuery idioms follow
below.

### `SC1` — Cross-section sweep & geometry inspection

Run `check_cross_sections(part.solid, axis="X", step=2.0)` (or
`structural_check.py <target> --checks sc1 --axes X Y Z --json`) for exact 2D
planar area, centroid, 2D inertia tensor, principal moments, elastic section
modulus `Z_min`, minimum continuous ligament, closed-vs-open torsion
classification (`2 * A_m * t` vs. open Saint-Venant `J`), and anisotropic FDM
stress checks. For visual SVG section profiles, pair with
[`section_slicer.py`](../../../../../vibe_cading/tools/section_slicer.py) and
[`face_distances.py`](../../../../../vibe_cading/tools/face_distances.py):

```bash
python3 vibe_cading/tools/section_slicer.py tmp/part.step --axis Z --sweep 2 --out tmp/sections --report
python3 vibe_cading/tools/section_slicer.py tmp/part.step --axis X --at 2.0 5.0 10.0 --out tmp/sections --report
```

In a standalone CadQuery project without vibe-cading, intersect `wp.val().wrapped`
with a planar face via `OCP.BRepAlgoAPI.BRepAlgoAPI_Common` and evaluate
`GProp_GProps` via `BRepGProp.SurfaceProperties_s`.

### `SC2` — Concave edge / stress-riser audit

Run `check_concave_edges(part.solid, min_r_over_t=0.25)` (or
`structural_check.py <target> --checks sc2 --json`) to detect sharp re-entrant
edges (`r = 0`), concave cylindrical/toroidal fillets (`r > 0`), and local
governing wall thickness `t` via adjacent-face rays (with optional
`exclude_downward_chamfers` for `OH2`/`B2` bevels; full `180°` semicircular
U-groove bottoms are skipped by the `< 175°` hole filter). Inspect curved
surfaces via
[`face_catalog.py`](../../../../../vibe_cading/tools/face_catalog.py)
(`catalog_faces_from_solid(part.solid)`).

### `SC3` — Cantilever deflection & root measurement

Run `check_cantilever_strain(length_mm=..., thickness_mm=..., deflection_mm=..., profile="uniform", shape_or_wp=part.solid, root_point=..., bend_normal=...)`
to evaluate all four `ST3` beam profiles, verify print-frame arm orientation
against `+Z`, and measure actual built root thickness `t` via B-Rep rays.

### `SC4` — Fasteners, holes & boss walls

Run `check_fastener_margins(part.solid)` (or
`structural_check.py <target> --checks sc4 --json`), which combines
[`hole_finder.py`](../../../../../vibe_cading/tools/hole_finder.py) with
horizontal teardrop `+Z` apex detection (`r * sqrt(2)`), regular hex-nut pocket
vertex detection (unchamfered planar entry wires up to `30 mm` circumdiameter),
radial edge-ligament rays (`L_s`, `e_d`), hole-to-hole pitch (`p`), and coaxial
boss radial wall checks (`w_boss`; `min_boss_wall_ratio` scales `ID_bore`, so
raise it explicitly when auditing heat-set insert bosses against `OD_insert`).

### `SC5` — Load-axis orientation & kinematic interlock check

Run `check_load_axis(...)` (or pass `--load-axis X Y Z` / declare
`ManufacturingIntent.structural.load_cases`) to verify print-frame load angles
against `+Z`, and `check_interlock(male, female, release_axis=..., max_travel_mm=...)`
to verify `≈ 0` seated interference and `> 0` peak interference along the
release/load-transfer path. Verify monolithic contiguity with
[`check_topology.py`](../../../../../vibe_cading/tools/check_topology.py)
(`check_solid("LoadedBracket", part.solid)`) or `assert part.solid.solid_count == 1`.

Always confirm a deliberately failing positive control reports a failure first.
See [`build123d.md`](build123d.md) for the matching `build123d` idioms.
