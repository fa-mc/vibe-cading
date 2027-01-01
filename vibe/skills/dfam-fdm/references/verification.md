# DfAM-FDM verification

Tool-neutral checks to run before export. C1 and C4 work on any triangle mesh
with outward normals (a tessellated B-rep, an STL, a Blender mesh); C2, C3, C3b,
C5 and C6 need a closed solid or watertight mesh (inside/outside tests,
sections, intersection volumes). Stack adapters show the idiom.

Every check below follows two rules:

- **State the falsifier.** Each check lists the result that would mean the part
  fails. A check with no achievable failing result is not evidence.
- **Positive control first.** Before trusting a check's "nothing found", run it on a
  body known to contain the defect and confirm it reports it. A mis-built probe
  and a clean part look identical otherwise. The controls listed are the minimum.

The mesh must be in the **print frame**: build direction +Z, bed at the part's
minimum Z.

Not every rule has a check: orientation (O1–O3), B1 and B3, strength (S1–S3)
and hardware (H1–H3) are design decisions, reviewed against their rules, not
measured.

## C1 — Overhang map (rules OH1–OH3, OH5, B2)

For each triangle with unit normal `n̂` (not lying on the bed plane): it overhangs
beyond the limit when

    n̂.z < −sin(θ_max)

(A face leaning `α` from vertical has `n̂.z = −sin α`; a vertical wall has 0, a
horizontal ceiling −1.) Report the total flagged area and the flagged regions'
locations. Faces exactly at `θ_max` pass; allow a small epsilon so
floating-point noise does not flag them.

- **Falsifier:** flagged area > 0 outside faces you have classified as bridges (C2)
  or recorded as accepted deviations.
- **Positive controls:** a slab standing on a thin pier reports its underside area
  (minus the pier);
  a wedge leaning 60° from vertical is flagged and one leaning 30° is not (at
  `θ_max` = 45°).
- **Note:** a horizontal bridge is also flagged here (n̂.z = −1); C2 decides
  whether it is a legal bridge.

## C2 — Bridge spans (rule OH4)

A bridge is printed as straight strands, each of which must **start and end on
material**. For each flagged region from C1 that is horizontal (n̂.z ≈ −1): mark
its edges as *supported* (material directly below) or *free*. The region is a
legal bridge only if some strand direction exists in which every strand across
the region runs from a supported edge to a supported edge with length
≤ `L_bridge`. Free edges are allowed only where they run parallel to the strands
(the open sides of a deck on two piers); a strand that ends at a free edge ends
in mid-air.

So: supported on all sides (and convex) → span is the region's minimum width (the
smallest distance between two parallel supporting lines); supported on
two opposite sides only → span is the distance between those sides, however
narrow the region; any hole or free edge *inside* the region (an annular step,
a deck with a hole through it) → not a bridge, because strands end at the hole.

- **Falsifier:** no strand direction satisfies the rule — a span > `L_bridge`, a
  region supported on one side only (a cantilever), or strands ending at an
  interior free edge.
- **Positive controls** (`L_bridge` = 10 mm): a 20 × 5 mm deck supported only on
  its two 5 mm ends is flagged (span 20); the same deck supported only on its
  20 mm sides is not (span 5); a counterbore opening toward the bed (annular
  step) is flagged, and the same counterbore with a one-layer sacrificial
  membrane (OH5 (a)) is not.

## C3 — Minimum wall thickness (rules M1–M4)

Sweep cross-sections along each axis over the part's full range (do not hand-pick
stations), measure the thinnest solid width per section, and rank sections by it.
An alternative on solids: from every sampled surface point, ray-cast (or march)
inward along `−n̂` and record the distance to the opposite surface. Report **every**
location under `max(3e, 4h)`, not only the minimum, and classify each one **by the
direction it is thin in** first:
- thin along Z (the probe ran vertically) → a floor or plate: fails under `4h` (M2);
- thin in the layer plane → measure again across it, in the layer plane,
  perpendicular to the first direction: thin both ways (both < `3e`) → a pin or
  post, fails under `3e` (M3); otherwise a wall, fails under `2e` (M1).

Sample points densely on every face (spacing about `e`), not one point per mesh
facet: flat faces mesh to a few large facets, and a wall that tapers across one
would be missed. Sacrificial features (M2's exceptions) will be reported; record
them as deliberate exceptions.
Modeled text strokes are in-plane features like any other (M4: stroke ≥ `2e`).
If marching in discrete steps rather than ray-casting, the step must not exceed
the narrowest gap in the part (a step larger than a gap jumps across it and
misses the wall beyond); `h` is a safe default.

- **Falsifier:** an in-plane wall < `2e`, pin/post < `3e`, or Z-thin floor < `4h`,
  not recorded as a deliberate exception. (A 4-layer floor passes even though it
  is thinner than `2e`.)
- **Positive controls:** a block with a 0.3 mm-thick fin protruding 6 mm from one
  face reports the fin; a plate carrying a 2.1`e` wall and a separate 2.5`e` pin
  reports both, the pin classified as a pin; a rib tapering from 3.0 mm to a
  0.6 mm tip reports the tip (within the sample spacing); a 3-layer floor is
  reported.

## C3b — Small holes (rule M3)

List every hole (cylindrical or slot-shaped void) with its diameter or width.

- **Falsifier:** a hole narrower than about `3n` that is meant to print to size
  (rather than be drilled, or serve as a pilot mark).
- **Positive control:** a 1.0 mm hole is listed and flagged at `n` = 0.4.

## C4 — Layer grid (rules M2, M4)

List the Z heights of all horizontal faces. Flag those not within a small tolerance
of a multiple of `h` (measured from the bed). If the first layer has its own
height `h₀`, measure from `h₀` instead: valid heights are `h₀ + k·h` for integer `k ≥ 0`.

- **Falsifier:** a flagged height on a feature whose height matters (a fit step,
  a floor top). Cosmetic heights may stay off-grid.
- **Text relief (M4):** the grid test does not catch a relief that is on-grid but
  too shallow. Measure each text feature's relief directly — the Z difference on
  horizontal faces (or normal offset on vertical faces) between the text face
  and the surface it is raised from or sunk into — and fail it under `2h`.
- **Positive control:** a step at 1.1 mm with `h` = 0.2 is flagged; one at 1.2 mm is not.

## C5 — Floating islands (rules OH1, P1)

Slice at every layer from the bed up. Any connected region of a layer that has no
material directly below it in the previous layer (and is not on the bed) starts in
mid-air: a detached body, or a lug hanging below an overhang. A bridge deck or a
cantilever attached at the same layer is part of a supported region and is not
reported here — C1 and C2 cover those. Resolution is one layer.

- **Falsifier:** any island reported.
- **Positive controls:** a body floating above a box is reported; a deck on two
  piers is not.

## C6 — Fits (rules F1–F4)

For mating parts, check *function*, not shape (see vibe-cading
`vibe/INSTRUCTIONS.md` §3, *Kinematic Checks for Mechanisms*): seated
interference ≈ 0, and nonzero interference only along the intended
retention/removal path. Confirm every clearance and fastener bore traces back to
standard size tables and the tolerance model (never a bare literal), and that
any new metal-to-plastic press-fit or self-tapping/self-broaching bore is either
sized from primary-source or standard hardware OD plus the `press` grade of a
profile user-calibrated on the target printer and material (not an uncalibrated
shipped starting-point profile), or paired with a compact multi-bore fit-test
coupon (self-tapping screw pilot holes follow H3).

- **Falsifier:** nonzero seated interference (other than a deliberate press fit
  modeled from the `press` grade), a clearance or fastener bore with no
  size-table / tolerance-model source, or a new metal-to-plastic press-fit /
  self-broaching bore with neither primary-source/standard OD + user-calibrated
  `press`-grade sizing nor a paired fit-test coupon.
- **Positive control:** a deliberately overlapping pair reports its interference.

## Reporting

For each check, report: the parameters used (`n`, `e`, `h`, `h₀` if ≠ `h`, `θ_max`, `L_bridge`), the
positive-control result, the result on the part, and the disposition of each
finding (fixed by rule X / accepted deviation with reason).
