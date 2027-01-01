# DfAM-FDM rules

Tool-neutral. Symbols (`n`, `e`, `h`, `θ_max`, `L_bridge`) are defined in
[`../SKILL.md`](../SKILL.md) § Inputs. Numbers given as defaults are starting
points for a typical 0.4 mm-nozzle printer, not material properties; where a fit or
feature is fussy, a printed test coupon beats any default here.

Conventions: **build direction** is +Z; the **bed face** is the face that sits on
the build plate (Z = 0 in the part's print frame). "XY" means in the layer plane.

## Orientation

**O1 — Choose orientation first, and record it.** Orientation decides which
surfaces overhang, which holes are round, how strong each feature is, and where
the seams and support scars land. Changing it later invalidates most other
decisions. Prefer the orientation that (in priority order) needs no supports,
puts the primary load in the layer plane (S1), keeps accuracy-critical features
in XY, and gives the largest flat bed face.

**O2 — Accuracy-critical features belong in XY.** XY position is set by motion
control; Z is quantized to `h`. Round holes and pins whose roundness matters
print best with their axis along Z. A horizontal hole droops at its crown (OH3).

**O3 — Splitting is a legitimate fix.** If no single orientation satisfies O1,
split the part into separately printed pieces joined by fasteners, pins, or
dovetails, each printed in its own best orientation. Each piece is its own part
(in vibe-cading: its own class — see *Multi-Part Assemblies*).

## Overhangs and bridges

**OH1 — Self-supporting limit.** A downward-facing surface prints without support
if it leans no more than `θ_max` from vertical (default 45°; well-cooled PLA often
manages 50–60°). Faces on the bed are exempt.

**OH2 — Downward edges: chamfer, don't fillet.** A fillet on a downward-facing
edge starts at 90° (horizontal) at its tangent line and always has an unsupported
strip. Replace it with a chamfer at ≤ `θ_max` from vertical. Fillets on
upward-facing and vertical edges are fine.

**OH3 — Horizontal holes: teardrop or flat-top.** A round hole with a horizontal
axis has a crown whose overhang angle approaches 90° near the top, so the top of
the bore sags. Replace the top with a point whose
flanks lean at most `θ_max` from vertical (teardrop, apex up; 45° is standard) or a flat chord bridge placed no higher than `r·sin θ_max` above the hole axis
(above that height the remaining arc overhangs beyond `θ_max`); at that height
the chord spans `2r·cos θ_max` (a lower chord is wider), and the span must
satisfy OH4. If the hole
is a precise fit, prefer re-orienting (O2) over either.

**OH4 — Bridges.** A horizontal downward surface is printable only if it spans
between two supports and the span is ≤ `L_bridge` (default 10 mm, conservative
for PLA). It must be anchored at both ends; a horizontal face supported on one
side only is a cantilever overhang (fails OH1).

**OH5 — Counterbores and steps that open toward the bed.** When a hole narrows
moving away from the bed (a counterbore opening downward), the step is an annular
90° overhang. Three fixes, in order of preference:
- **(0) Flip** the part so the counterbore opens upward.
- **(a) Sacrificial membrane:** one or two layers (`h` each) of solid material
  plugging the narrow bore just above the step, so the step prints as an
  ordinary bridge; drill or poke it out after printing. The counterbore depth is
  unchanged.
- **(b) Stepped bridging:** the first layer above the step bridges across the
  large bore leaving a slot as wide as the narrow bore; the next layer bridges
  perpendicular to it leaving a square; the round bore continues above. Nothing
  is removed afterwards.

## Minimum features

**M1 — Walls are multiples of `e`.** Minimum wall is `2e` (two perimeters);
structural walls usually 3–4 `e`. Widths that are not close to a multiple of `e`
produce gap-fill or voids inside the wall.

**M2 — Heights snap to `h`.** The slicer quantizes Z to layers. A feature whose
height is not a multiple of `h` is rounded by the slicer, not by you; for steps
that matter, pick multiples of `h`. Horizontal plates and floors: at least
4 layers — except deliberately sacrificial features (OH5 (a) membranes, B3 mouse
ears, P1 breakaway supports), which are meant to be thin; record each as a
deliberate exception.

**M3 — Small features.** Pins and posts narrower than about `3e` are fragile
and print poorly (the nozzle dwells on a tiny layer and overheats it). Holes
narrower than about `3n` close up — drill them to size or model them
as a pilot mark only.

**M4 — Text and markings.** Stroke width ≥ `2e`; embossed height or engraved depth
≥ `2h`. Put text on top or vertical faces; on the bed face it prints only if it is
engraved, and the first layer blurs it.

## First layer and bed

**B1 — Elephant's foot.** The first layers squash outward. On bottom edges that
mate or must be dimensionally accurate, add a chamfer leaning no more than
`θ_max` from vertical (45° at the default), about `2h`–`2.5h`
(0.4–0.5 mm at `h` = 0.2).

**B2 — No fillets on bed edges.** A fillet on a bed edge is a downward overhang
starting at 90° (OH2). Chamfer instead.

**B3 — Bed contact.** Tall, narrow parts and parts with small footprints peel or
tip. Widen the base, add sacrificial "mouse ears" (thin `h`-thick discs at
corners), or re-orient. Large flat plates warp at the corners: add ribs or
corner relief rather than relying on the bed.

## Fits and assembly

**F1 — Clearances come from the tolerance model.** Never hard-code a clearance in
geometry; take it from the project's tolerance profile by fit grade (vibe-cading:
`free` / `slip` / `press` with `radial` / `axial` / `slot` allowances, see
[`docs/print-tolerances.md`](../../../../docs/print-tolerances.md)). There,
`radial` applies across the feature's cross-section and `axial` along its cut
axis — the feature's frame, not the print frame. The model does not vary `radial`
with print orientation, so a precise horizontal hole is handled by re-orienting
(O2) or a test coupon, not by swapping allowances.

**F2 — Print-in-place gaps.** Parts printed already assembled need an XY gap from
the tolerance model (F1; vibe-cading's print-in-place hinge uses the `free`
grade's `radial`), confirmed by a print-in-place test coupon, and at least two
layers (`2h`) of Z gap — a one-layer gap's roof sags and fuses. Every gap
surface must satisfy OH1–OH4 on its own (the gap's roof is an overhang).

**F3 — Holes print undersize.** Small vertical holes come out smaller than modeled
(polygon facets and inward squish). That is what the radial allowance in F1
compensates; do not add a second, ad-hoc enlargement.

**F4 — Fastener bores and no blind press-fit extrapolation.** Derive fastener
clearance bores from standard nominal fastener tables plus the project's tolerance
profile (F1; vibe-cading: `METRIC_SIZES` / `IMPERIAL_SIZES` or standard screw/hole
primitives with `resolve_profile(profile)`, see
[`docs/screws.md`](../../../../docs/screws.md)), never bare magic floats. For new
metal-to-plastic press-fit or self-tapping/self-broaching bores (e.g., metal
servo splines, shafts, pins, or bosses pressed into FDM plastic; self-tapping
screw pilot holes always confirm with a test coupon per H3), never blindly copy
an uncompensated interference offset from unrelated hardware — small FDM bores
already shrink inward (F3), and rigid metal will not yield. Either size the bore
from the primary-source or standard hardware OD plus the `press` grade of a
tolerance profile **calibrated on the target printer and material** (using F1's
bore-shrinkage allowance, not an extra ad-hoc enlargement under F3; in
vibe-cading, a user-calibrated profile via `ProfileCalibrationGauge` /
`calibrate.py` in [`docs/print-tolerances.md`](../../../../docs/print-tolerances.md),
not an uncalibrated shipped starting-point profile), or — when the hardware OD
is unverified or no calibrated profile exists for that printer and material —
ship a compact, labeled multi-bore fit-test coupon spanning the candidate bore
diameters alongside the nominal part.

## Strength

**S1 — Layers are the weak direction.** Inter-layer bonding is substantially
weaker than along-filament strength. Orient so tension and bending stress run in
the layer plane; never make a load path that peels layers apart.

**S2 — Snap-fits and cantilevers lie in XY.** A snap-fit arm or living hinge must
have its length in the layer plane so its bending strain runs along filaments.
Size the deflection to the material: PLA is brittle (small allowable strain),
PETG and nylon tolerate much more. An arm printed upright will snap at a layer line.

**S3 — Re-entrant corners.** Add an XY fillet or radius to internal corners on
stressed features. (In XY a fillet is not an overhang; OH2 only concerns
downward-facing edges.)

## Hardware

**H1 — Heat-set inserts.** Use the insert vendor's hole diameter and depth (hole
slightly deeper than the insert); keep a wall of about 0.5–1× the insert's outer
diameter per side (or the vendor's recommended boss diameter). Insert along Z from the top where possible.

**H2 — Captive nuts.** Hex pocket with the fit-grade clearance. A roofed pocket's
roof is a bridge, so its span (about the nut's width across flats plus clearance)
must satisfy OH4: M2–M5 are well within the 10 mm default, M6 (10 mm across flats)
and larger exceed it. If the screw hole passes through the roof (the usual case),
the roof is a region with a hole in it, not a bridge, at any nut size: treat it
per OH5 (flip, sacrificial membrane, or stepped bridging). The slicer picks the
bridge direction. For a nut fully enclosed mid-print, design for a
pause-and-insert before the first roof layer.

**H3 — Screws into plastic.** Self-tapping screws need a pilot hole of about the screw's
core (minor) diameter — confirm with a test coupon — and enough perimeters
(walls ≥ 3–4 `e`) for the thread to bite; machine screws need an insert (H1) or nut
(H2) for anything repeatedly assembled.

## Supports

**P1 — Design supports out.** Every rule above exists to remove the need for slicer
supports. If one is unavoidable, prefer, in order: re-orient (O1), split (O3), a
designed-in breakaway support (a thin rib with a `h`-sized air gap at its top), and
only last slicer supports — recorded as an accepted deviation with the reason.

## Slicing and manufacturing intent

When exporting a part with slicer hints or `ManufacturingIntent` metadata
([`docs/manufacturing-intent.md`](../../../../docs/manufacturing-intent.md)),
pair support-free geometry with compatible slicing defaults:

**SI1 — Wall order and overhang cooling on support-free slopes.** Never emit
`SlicingHints.wall_order = "outer_inner"` (or the `outer_walls_first` constraint
rule) on bodies with unsupported overhangs or 45° slopes when
`supports.policy == "none"` — outer-first perimeters print unsupported in
mid-air before inner walls can anchor them. Use `wall_order = "inner_outer"`
with the `precise_wall` constraint rule instead. For PETG overhangs, note in
`cooling_note` / slicer settings to pair reduced overhang speed with moderate
overhang fan (~65% rather than ~90%, which chills PETG overhang tips before
bonding), and use slicer-native `archimedeanchords` bottom fill or small-area
flow compensation on circular/slotted first-layer footprints.

**SI2 — Forbid scarf seams on PETG and small cylinders.** Set
`SlicingHints.scarf_seam = "forbid"` (with `seam_policy` set to `"aligned"` or
`"rear"`) for PETG and small-diameter cylindrical features (`< 15 mm` OD) —
external scarf ramps starve viscous PETG along short perimeters, producing
pitted bands or torn seams.
