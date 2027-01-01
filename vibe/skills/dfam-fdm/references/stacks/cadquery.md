# DfAM-FDM — CadQuery adapter

Maps the tool-neutral rules ([`../rules.md`](../rules.md)) and checks
([`../verification.md`](../verification.md)) to CadQuery idioms. It adds no rules.
Paths and classes below are vibe-cading's; in another CadQuery codebase, use the
idiom and skip the pointer.

In vibe-cading, run the automated B-Rep verification suite directly via CLI (or
the `inspect_model` MCP tool) rather than copy-pasting the snippets below into
`tmp/`:

```bash
python3 vibe_cading/tools/dfam_check.py <module.path.ClassName> --json
python3 vibe_cading/tools/dfam_check.py <path.step> --rotate 90 0 0 --json
```

The standalone reference implementations below document the underlying CadQuery /
OCCT checks and positive controls for non-vibe-cading codebases (and match
[`vibe_cading/tools/dfam_check.py`](../../../../../vibe_cading/tools/dfam_check.py),
tested in `tests/tools/test_dfam_check.py`).

## Print frame

CadQuery parts in vibe-cading already sit on Z = 0 when their primary datum is the
print bed (*Absolute Zero-Datum Consistency*). When the part's datum is something
else (a rotation axis, a mating face), state the transform to the print frame in the
design artifact and apply it before running any check:

```python
# In vibe-cading, part.solid is a backend-neutral Solid:
printable = part.solid.rotate("X", 90)                        # example re-orientation
bb = printable.bounding_box()                                 # exact B-rep bounds (BRepBndLib.AddOptimal_s)
printable = printable.translate((0, 0, -bb.zmin))

# If passing to standalone CadQuery Shape snippets below, convert with:
# shape = printable.to_cadquery().val()
```

## Rule idioms

| Rule | CadQuery idiom |
|---|---|
| B1, B2 — bed edges | `.edges("<Z").chamfer(c)`, never `.fillet()` |
| OH2 — other downward edges | `.faces("-Z")` selects only exactly-horizontal downward faces (and includes the bed face); for inclined downward faces select by normal as C1 does. Chamfer the edge; a horizontal ceiling itself is an OH4 bridge, not fixed by chamfering its edges |
| OH3 — horizontal hole | `vibe_cading.mechanical.holes.TeardropHole` (builds on `XY` with bore along `-Z` and apex `+Y`; apply `.rotate("X", 90)` on the returned `Solid` for a horizontal Y-axis bore with `+Z` apex) or `teardrop_cutter` below for standalone probes |
| OH5 (a) — sacrificial membrane | after cutting a counterbore that opens toward the bed, `union` a disc of the **counterbore's** diameter occupying `[z_step, z_step + h]` (just above the step). It must cover the narrow bore *as cut* (toleranced), so do not size it to the nominal narrow bore; the excess merges into solid material. The counterbore depth is unchanged |
| M1, M2 — sizes in `e` / `h` | derive dimensions from named constants (`WALL = 3 * LINE_WIDTH`), not literals (*Code Quality* rules) |
| F1 — fits | `vibe_cading.print_settings.resolve_profile(profile)` (`ProfileSpec` = `ToleranceProfile \| str \| None`) → `profile.free` / `.slip` / `.press`; pass `profile=` to `.to_cutter()` |
| F4 — fastener & metal-to-plastic bores | Fastener clearance bores: prefer `ClearanceHole(METRIC_SIZES[size]["clearance"], ..., profile=profile)` or `MetricMachineScrew.from_size(...).to_cutter(profile=profile)` / `ImperialMachineScrew.from_size(...).to_cutter(profile=profile)`; use the tighter `METRIC_SIZES[size]["major"] / 2 + profile.free.radial` (imperial: `IMPERIAL_SIZES[size]["major_dia"] / 2 + profile.free.radial`) only for compact hub bores clearing thread major OD, never bare literals. Metal-to-plastic press/self-broaching bores: `hardware_od / 2 + profile.press.radial` on a profile user-calibrated for the target printer and material (`calibrate.py`, not a shipped starting-point profile), or a compact, labeled multi-bore fit-test coupon (see [`cad-pitfalls.md`](../../../../references/cad-pitfalls.md) *Parameter Sweeps and Test Fits*) |
| H1 — heat-set inserts | `vibe_cading.mechanical.inserts.HeatSetInsert` (vendor-sized; its `to_cutter` ignores `profile`) |
| H2 — captive nuts | `vibe_cading.mechanical.nuts.metric.MetricHexNut(...).to_cutter(profile=profile, fit="captive")` |
| S3 — XY corner fillets | `.edges("|Z")` selects every vertical edge, outer ones included; narrow it to the stressed internal edges (e.g. with a `BoxSelector` or by filtering edge positions) before `.fillet(r)` |

```python
import math
import cadquery as cq

def teardrop_cutter(r, length):
    """Horizontal teardrop hole along world Y, apex pointing +Z (print frame).

    r is the already-toleranced radius: nominal_d / 2 + profile.free.radial.
    """
    apex = r * math.sqrt(2)          # the two 45° tangents from the circle meet here
    t = r / math.sqrt(2)             # tangent points, 45° either side of the crown
    profile = (cq.Workplane("XZ")
               .moveTo(-t, t).lineTo(0, apex).lineTo(t, t)
               .threePointArc((0, -r), (-t, t)).close())
    return profile.extrude(length / 2, both=True)
```

This is a standalone probe idiom. In vibe-cading model code, use
`vibe_cading.mechanical.holes.TeardropHole` (which resolves tolerances from
the profile per F1), per the *Generic Tooling* rule.

Control: the cutter's `BoundingBox().zmax` equals `r·√2`; C1 on a block with this
hole reports 0, the same block with a round hole reports the crown (> 0).

## Check idioms

**C1 — overhang map.** Use exact analytical normals and areas for planar faces and
Z-axis cones (so 45° conical chamfers — e.g. B1/B2 bed chamfers around cylinders
and bottom holes — are not falsely flagged by chordal tessellation bias), and
tessellate remaining curved faces per-face (triangle winding from
`Face.tessellate()` follows face orientation, giving outward normals):

```python
from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib


def _exact_bbox(shape):
    bb = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape.wrapped, bb, False)
    assert not bb.IsVoid(), "empty shape"
    return bb.Get()


def overhang_area(shape, max_overhang_deg=45.0, bed_z=0.0, tol=0.05, eps=1e-6):
    """Area (mm²) of surfaces leaning more than max_overhang_deg from vertical."""
    zmin = _exact_bbox(shape)[2]
    assert abs(zmin - bed_z) < 1e-6, f"not in print frame: zmin={zmin}, bed_z={bed_z}"
    limit = -math.sin(math.radians(max_overhang_deg)) - eps   # faces AT the limit pass
    area = 0.0
    for f in shape.Faces():
        gt = f.geomType()
        if gt == "PLANE":
            nz = f.normalAt().z
            if nz < limit and not (nz < -0.999 and f.Center().z <= bed_z + 1e-6):
                area += f.Area()
            continue
        if gt == "CONE" and abs(BRepAdaptor_Surface(f.wrapped).Cone().Axis().Direction().Z()) > 1 - 1e-6:
            if f.normalAt().z < limit:
                area += f.Area()
            continue
        verts, tris = f.tessellate(tol)
        for a, b, c in tris:
            pa, pb, pc = verts[a], verts[b], verts[c]
            n = (pb - pa).cross(pc - pa)
            twice = n.Length
            if twice == 0:
                continue
            on_bed = max(pa.z, pb.z, pc.z) <= bed_z + 1e-6
            if n.z / twice < limit and not on_bed:
                area += twice / 2
    return area
```

In vibe-cading, [`dfam_check.py`](../../../../../vibe_cading/tools/dfam_check.py)
runs the full C1–C5 suite; its C1 output separates steep non-bridge overhangs
(`non_bridge_area_mm2`) from horizontal downward ceilings
(`horizontal_ceiling_area_mm2`, checked by C2).

`eps` keeps faces exactly at `θ_max` (e.g. teardrop flats) from being flagged by
floating-point noise. Positive controls (`θ_max` = 45°): a 10×10×10 box on the
bed → 0; a wedge whose face leans 30° → 0; a wedge 10 mm tall and 10 mm wide
whose underside leans 60° from vertical (so 17.32 mm deep) → 200 mm²
(= 10 × 10 / cos 60°); a 10×10×2 slab whose underside is at Z = 5, standing on
a 1×1 pier from the bed → 99 mm² (underside minus the pier); a cylinder or
bottom hole with a 45° bed chamfer → 0 at `θ_max` = 45° (flagged at 40°).

All C1–C5 snippets take a `Shape` (use `wp.val()` for a single solid or compound;
if a `Workplane` holds multiple uncombined solids from `.add()`, pass
`cq.Compound.makeCompound(wp.vals())` so none are silently dropped).

**C2 — bridge spans.** Implemented in
[`dfam_check.py`](../../../../../vibe_cading/tools/dfam_check.py)
(`check_bridges`): takes the horizontal downward ceiling regions C1 flags
(`f.geomType() == "PLANE"`, `f.normalAt().z < -0.999`, and `f.Center().z > bed_z + 1e-6`
— the bed face is not a bridge). A face with inner
wires (`len(f.innerWires()) > 0`, e.g. an annular counterbore step) fails
outright. For the rest, each outer edge is classified as supported by testing points
just below and just outside it with `BRepClass3d_SolidClassifier`, then strand spans
are measured between supported edges per `verification.md` C2. Control: a block
`cq.Workplane().box(20, 20, 10, centered=(True, True, False))` with
`.faces("<Z").workplane().cboreHole(3.4, 6.5, 3)` has a step face with one inner
wire; after unioning a 0.2 mm membrane disc (Ø6.5, the counterbore diameter, at Z = 3, with CadQuery's
default `clean=True`) the step face has none.

**C3 — wall thickness.** `section_slicer.py` supplies cross-section SVGs and edge
tables, not thicknesses. Measure with exact B-rep ray-casting from dense surface
samples on every tessellation triangle instead, so the data picks the stations,
and keep **every** thin spot:

```python
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.IntCurveSurface import IntCurveSurface_In, IntCurveSurface_Out


def thin_spots(shape, e=0.45, h=0.2, spacing=None, tol=0.02):
    """Sorted [(thickness, kind, point)] for every spot thinner than max(3*e, 4*h).

    Uses exact B-rep ray-casting from dense interior samples on every
    tessellation triangle (spacing <= `spacing`, default `e`): flat faces
    tessellate to two triangles at any `tol`, so centroids alone miss walls that
    taper across a face, while exact rays avoid jumping narrow gaps (< `h`) or
    adding chordal thickness bias on curved faces. `kind` is "floor"
    (|n.z| > 0.9), "pin" (in-plane width < 3*e) or "wall".
    """
    spacing = e if spacing is None else spacing
    threshold, pin_limit = max(3 * e, 4 * h), 3 * e
    ray = IntCurvesFace_ShapeIntersector()
    ray.Load(shape.wrapped, 1e-6)
    verts, tris = shape.tessellate(tol)
    z = cq.Vector(0, 0, 1)
    hits = []
    for a, b, c in tris:
        pa, pb, pc = verts[a], verts[b], verts[c]
        n = (pb - pa).cross(pc - pa)
        if n.Length == 0:
            continue
        n = n.normalized()
        pa, pb, pc = max(
            ((pa, pb, pc), (pb, pc, pa), (pc, pa, pb)),
            key=lambda t: (t[1] - t[0]).Length,     # longest edge as ab avoids sliver oversampling
        )
        ab, ac = pb - pa, pc - pa
        L = ab.Length
        e1 = ab / L
        e2 = n.cross(e1)
        cx, cy = ac.dot(e1), ac.dot(e2)
        if cy <= 0:
            continue
        ny = max(1, math.ceil(cy / spacing))
        for j in range(ny):
            t_y = (j + 0.5) / ny
            x0, x1 = t_y * cx, L + t_y * (cx - L)
            nx = max(1, math.ceil((x1 - x0) / spacing))
            for i in range(nx):
                x = x0 + (x1 - x0) * (i + 0.5) / nx
                p = pa + e1 * x + e2 * (t_y * cy)
                d = -n
                ray.Perform(
                    gp_Lin(gp_Pnt(p.x, p.y, p.z), gp_Dir(d.x, d.y, d.z)),
                    -tol - 1e-3,
                    threshold + tol + 1e-3,
                )
                pts = [
                    (ray.WParameter(k), ray.Transition(k))
                    for k in range(1, ray.NbPnt() + 1)
                ]
                ins = [
                    w for w, tr in pts
                    if tr == IntCurveSurface_In and abs(w) <= tol + 1e-3
                ]
                if not ins:
                    continue
                t_in = min(ins, key=abs)
                outs = [
                    w for w, tr in pts
                    if tr == IntCurveSurface_Out and w > t_in + 1e-5
                ]
                if not outs:
                    continue
                t_out = min(outs)
                t = t_out - t_in
                if t >= threshold:
                    continue
                if abs(n.z) > 0.9:
                    kind = "floor"
                else:                               # measure across, in-plane, at mid-thickness
                    across = n.cross(z).normalized()
                    mid = p + d * ((t_in + t_out) / 2)
                    ray.Perform(
                        gp_Lin(
                            gp_Pnt(mid.x, mid.y, mid.z),
                            gp_Dir(across.x, across.y, across.z),
                        ),
                        -pin_limit,
                        pin_limit,
                    )
                    w_pos, w_neg = pin_limit, -pin_limit
                    for k in range(1, ray.NbPnt() + 1):
                        w, tr = ray.WParameter(k), ray.Transition(k)
                        if w > 1e-5 and tr == IntCurveSurface_Out and w < w_pos:
                            w_pos = w
                        elif w < -1e-5 and tr == IntCurveSurface_In and w > w_neg:
                            w_neg = w
                    kind = "pin" if (w_pos - w_neg) < pin_limit else "wall"
                hits.append((t, kind, p))
    return sorted(hits, key=lambda item: item[0])
```

Fail hits per `verification.md` C3 (allowing a `1e-6` boundary tolerance):
`floor < 4 * h - 1e-6`, `wall < 2 * e - 1e-6`, `pin < 3 * e - 1e-6`. Positive
controls (`e = 0.45`, `h = 0.2`): a 10 mm block with a 0.3 mm-thick fin protruding
6 mm from one face → `wall` hits at `0.300` (fails); a plate carrying a 2.1`e`
wall and a separate 2.5`e` square pin → `wall` hits at `0.945` (passes) and `pin`
hits at `1.125` (fails); a rib tapering from 3.0 mm to a 0.6 mm tip over 6 mm →
`wall` hits down to `≈ 0.70` within `spacing` of the tip (fails); a 3-layer floor
→ `floor` hits at `0.600` (fails), while a 4-layer cup floor → `floor` hits at
`0.800` (passes); twin 0.5 mm walls separated by a 0.1 mm gap → `wall` hits at
`0.500` from both sides; the block alone → none. Cost grows with
`surface area / spacing²`; for a quick first pass on a large part, scope to the
region you are changing or pass a larger `spacing`, then rerun at `spacing = e`
before sign-off.

**C3b — small holes.** In vibe-cading, run
[`dfam_check.py`](../../../../../vibe_cading/tools/dfam_check.py) (which calls
`hole_finder.find_cylindrical_features_from_solid(..., min_area=0.1, min_arc_deg=175.0)`
so small micro-holes down to `0.1 mm²` are caught while `< 175°` concave fillets are
skipped) or export STEP and run
`python3 vibe_cading/tools/hole_finder.py <file.step> --type holes` (`--min-area`
defaults to `0.5 mm²` for CLI/STEP inspection); otherwise list
concave cylindrical faces (`f.geomType() == "CYLINDER"`, skipping convex bosses and
fillets) with their radii. Both find **round** holes only; list slot-shaped voids
by inspection.

**C4 — layer grid.** `[f.Center().z for f in shape.Faces() if f.geomType() == "PLANE" and abs(f.normalAt().z) > 0.999]`,
then flag each `z > 1e-6` with `k < -1e-3 or abs(k - round(k)) > 1e-3` where `k = (z - h0) / h`
(`h0` = first-layer height, or 0 when it equals `h`; the part must be in the print
frame, bed at Z = 0, and the bed face itself is skipped). For M4 text relief
(which can sit on-grid yet be shallower than `2h`), compare each text face's Z
(or normal offset on vertical faces) against its surrounding surface. Control: a step at
1.1 mm with `h` = 0.2 is flagged, 1.2 mm is not.

**C5 — floating islands.** Cut the part into layer slabs of height `h` (using
`_exact_bbox` from C1 so cached tessellation never shifts bounds). Check slab 0
against the bed plane (`zmin`), then for each solid in slab `i ≥ 1`, translate
it down by `h` and intersect with slab `i−1`; zero volume means it starts in
mid-air. (Intersecting slab `i` with slab `i−1` directly is always empty — they
only share a plane.)

```python
def islands(shape, h):
    xmin, ymin, zmin, xmax, ymax, zmax = _exact_bbox(shape)
    cx, cy = (xmin + xmax) / 2, (ymin + ymax) / 2
    xlen, ylen = xmax - xmin, ymax - ymin
    found = []
    def slab(i):
        return (cq.Workplane().box(xlen + 2, ylen + 2, h, centered=(True, True, False))
                .translate((cx, cy, zmin + i * h)).val())
    for sol in shape.intersect(slab(0)).Solids():
        sol_zmin = _exact_bbox(sol)[2]
        if sol_zmin > zmin + 1e-6:
            found.append(sol_zmin)
    for i in range(1, int(math.ceil((zmax - zmin) / h))):
        below = shape.intersect(slab(i - 1))
        for sol in shape.intersect(slab(i)).Solids():
            if sol.translate(cq.Vector(0, 0, -h)).intersect(below).Volume() < 1e-9:
                found.append(zmin + i * h)
    return found
```

Bodies hovering in slab 0 (`0 < z < h`) report their exact bottom Z; higher
islands report the slab boundary at or just below their bottom (resolution `h`).
Positive controls: a box with a body floating beside it (including hovering at
Z = 0.1 mm at `h` = 0.2), not touching, reports that body; a plain box and a
deck on two piers report nothing. A cantilever attached at the same layer is not
reported — that is C1's job.

**C6 — fits.** In vibe-cading, `a.intersect(b).volume` on `Solid` (or
`a.intersect(b).val().Volume()` for raw `Workplane`s / `a.intersect(b).Volume()`
for `Shape`s) seated (expect ≈ 0) and along the removal path (expect > 0), per
the kinematic-evidence rule in `vibe/INSTRUCTIONS.md` §3.
