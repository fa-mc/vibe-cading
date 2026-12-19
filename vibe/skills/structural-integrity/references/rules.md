# Structural Integrity rules

Tool-neutral. Symbols (`sigma_xy`, `sigma_z`, `E_xy`, `eps_allow`, `n`, `e`, `h`,
`wall_loops`, `safety_factor`) are defined in [`../SKILL.md`](../SKILL.md) § Inputs.
Default strengths and strain limits are starting estimates, not certified material
properties; printed coupons and vendor datasheets supersede defaults whenever loads
are critical.

Conventions: **build direction** is `+Z` in the part's print frame; **XY** is the
layer plane. Design allowable stress along direction `dir` (`xy` or `z`) is:

    sigma_allow = sigma_dir / safety_factor

For ductile or isotropic non-FDM stock, substitute isotropic yield strength for
both `sigma_xy` and `sigma_z`, keeping all geometric rules active. Where a rule
interacts with printability (overhangs, bed edges, teardrops, inserts), the
referenced `dfam-fdm` rule IDs point to
[`../../dfam-fdm/references/rules.md`](../../dfam-fdm/references/rules.md).

## Load path and orientation

**ST1 — Align primary loads with filament planes, not Z-bonding.** Inter-layer
adhesion (`sigma_z`) is substantially weaker and far more scatter-prone than
in-plane strength (`sigma_xy`) — often 30–60% of `sigma_xy` depending on polymer,
nozzle temperature, cooling, and age. Orient parts so primary tension, peel, and
bending-fiber stress (`M / Z` normal stress) run within XY, never pulling layers
apart along `+Z`. (Check the bending *fiber* axis, not the transverse force vector:
a horizontal tip force on a vertical mast creates Z-axis bending tension at the
root.) If no single print orientation keeps every critical load in XY:

- split the part along a low-stress plane and join the pieces in their own optimal
  orientations (`dfam-fdm` `O3`, joined via `ST10`), or
- bypass Z-tension with a continuous metallic tie-bolt, threaded rod, or dowel so
  the polymer sees compression and bearing instead of peel.

## Stress concentrations and transitions

**ST2 — Fillet `r/t` floors on stressed roots and transitions.** Sharp internal
(re-entrant) corners concentrate stress by a factor `K_t` that rises rapidly as
`r / t → 0`, driving brittle crack initiation (especially in PLA and across layer
lines). On loaded cantilever roots, rib-to-wall junctions, boss bases, and stepped
cross-sections of governing wall thickness `t`:

- minimum floor: `r / t ≥ 0.25` on loaded internal corners;
- preferred target: `r / t ≥ 0.5–1.0` wherever mating envelope permits (sharply
  reducing `K_t` toward ~1.2–1.5 on typical stepped/shouldered transitions).

Where a stressed fillet sits on a vertical edge or faces upward, model it directly
in the 2D sketch or on the targeted 3D internal edge. If a downward-facing edge
would violate `dfam-fdm` `OH2`/`B2` (90° overhang at the tangent line), either
re-orient the part so the stressed corner lies in XY or faces up, or replace only
the downward strip with a ≤ `θ_max` chamfer and record the reduced `K_t` margin
under `ST12`. Never leave an unrecorded `r = 0` internal root on a loaded feature.

## Compliant features and snap-fits

**ST3 — Size snap-fits and cantilevers by strain limit and beam profile.** Lie
every flexing arm, clip, and living hinge flat in the XY layer plane so bending
strain runs continuously along perimeters (`dfam-fdm` `S2`). An arm printed upright
along `+Z` fractures at a layer interface well below catalog strain.

For small-deflection Euler-Bernoulli cantilevers of free length `L` (root tangent
to contact line), root thickness `t`, root width `b`, and required tip deflection
`y` (derived from actual engagement interference after applying `ToleranceProfile`
clearances):

- **Uniform rectangular beam** (constant `b`, `t`):
  - `eps_max = 1.5 * t * y / L^2` (equivalently `y_max = (2/3) * eps_allow * L^2 / t`)
  - `F = (b * E_xy * t^3 * y) / (4 * L^3)`
- **Linearly tapered thickness** (`t_tip = 0.5 * t`, constant `b`):
  - `eps_max ≈ 0.92 * t * y / L^2` (equivalently `y_max ≈ 1.09 * eps_allow * L^2 / t`)
- **Constant-width parabolic thickness** (`t(u) = t * sqrt(u / L)` from tip `u`):
  - `eps_max = 0.75 * t * y / L^2` (equivalently `y_max = (4/3) * eps_allow * L^2 / t`,
    uniform surface strain along the beam)
- **Linearly tapered width** (constant `t`, `b(u) = b * u / L` ideal point tip):
  - `eps_max = 1.0 * t * y / L^2` (finite tip width lands between `1.0` and `1.5`)

Tapered profiles eliminate dead material near the tip, distribute strain away from
the root, and reduce insertion force for the same deflection. Apply the root fillet
floor (`ST2`) so notch concentration does not multiply `eps_max`, and derate
`eps_allow` for repeated snap cycles (commonly 50–70% of single-assembly strain)
and creep-prone polymers. When `y / L > 0.1`, treat the linear formula as a lower
bound screening tool only and confirm on a printed test coupon.

## Fasteners, preload, and joints

**ST4 — Fastener edge distance, pitch, pull-out, tear-out, and bearing margins.**
Size every hole diameter `d_h` from the nominal fastener size plus the active
`ToleranceProfile` allowance (`docs/print-tolerances.md` — never a hardcoded
clearance literal). For a fastener carrying transverse shear `V` in a plate or ear
of thickness `t`, with center-to-free-edge distance `e_d` (so edge ligament is
`L_s = e_d - d_h / 2`):

- **Edge distance:** target `e_d ≥ 2.0 * d_h` (`L_s ≥ 1.5 * d_h`). Values in
  `1.5 * d_h ≤ e_d < 2.0 * d_h` require explicit calculation and an `ST12` record;
  never allow `L_s < 1.0 * d_h` on a loaded fastener.
- **Hole-to-hole pitch:** `p ≥ 3.0 * d_h` so bearing/tear-out zones do not coalesce.
- **Teardrop and hex-pocket offset:**
  - On a horizontal teardrop hole (`dfam-fdm` `OH3`), measure the `+Z` ligament
    from the **apex** (`r * sqrt(2)` above axis), not the circular crown (`r`).
  - On a hex-nut pocket, measure from the outermost vertex
    (`af_tol / sqrt(3)` where `af_tol` is the toleranced across-flats width),
    not across flats.
- **Explicit stress checks:**
  - *Bearing:* `sigma_b = V / (d_h * t) ≤ sigma_dir / safety_factor` (use `sigma_xy`
    where perimeter loops wrap a Z-axis hole; check `sigma_z` where bearing pushes
    across horizontal layers).
  - *Shear tear-out (two shear planes):* `tau_v = V / (2 * t * L_s) ≤ tau_allow`
    (use conservative `tau_allow ≈ 0.5 * sigma_dir / safety_factor` absent measured
    shear data, and lower for inter-layer shear planes).
  - *Net-section tension across width `W`:*
    `sigma_net = V / ((W - d_h) * t) ≤ sigma_dir / safety_factor`.
  - *Axial pull-out:* check shear plug area `pi * d_bear * t` under the washer,
    screw head, insert flange, or nut face (never the bare shank diameter), plus
    local bending of the flange around the hole.

**ST5 — Account for polymer creep and use metallic hardware for sustained clamp.**
Thermoplastics cold-flow and relax under sustained compressive preload — faster in
PLA, at elevated ambient temperatures, or near glass transition (`T_g`). Do not
rely on bare screw heads or plastic-on-plastic threads to retain critical preload:

- spread compressive load with flat washers or enlarged bearing pads so bearing
  stress stays well below compressive yield (especially in warm environments);
- for repeated assembly or structural tension, install heat-set threaded inserts
  (`dfam-fdm` `H1`) or captive metal nuts (`dfam-fdm` `H2`), never printed threads
  or self-tapping screws (`H3`);
- use metallic compression limiters (bushings/spacers) or shoulder bolts whenever
  high bolt clamp load must stay tight across thermal cycles or long durations;
- keep PLA below ~35 °C screened service temperature (~45–50 °C un-margined softening onset; see [`material-selection`](../../material-selection/SKILL.md) `MAT1`/`MC1`), switching to PETG, ABS/ASA, or PA for warm enclosures or motor mounts.

## Shells, bosses, and ribs

**ST6 — Prioritize perimeter shells over infill density.** In bending and torsion,
stress and stiffness are dominated by outer-fiber material farthest from the neutral
axis. Raising infill density from 20% to 60% adds substantial mass and print time
for modest bending gain compared with adding outer perimeter loops (`wall_loops`).
Design load-bearing skins explicitly in multiples of `e` (XY) and `h` (Z):

- hollow-cored wall thickness per side: `≥ wall_loops * e` (plus core space if
  infill is expected to stabilize skins against local buckling);
- thin solid ribs/webs formed purely by opposing perimeters: `≥ 2 * wall_loops * e`
  when full solid perimeter fill is required, or explicitly state the intended
  perimeter count so narrow walls do not silently fall back to weak gap-fill.

Never rely on slicer-only overrides (like "100% infill") as an undocumented cure
for an under-sectioned CAD wall.

**ST7 — Boss OD/wall ratios and rib/gusset proportions.**

- **Bosses:** size annular radial wall `w_boss = (OD_boss - ID_pocket) / 2` to
  resist hoop stress during press-fitting, heat-setting, and tightening:
  - unloaded locating boss: `w_boss ≥ max(3 * e, 0.5 * ID_hole)`;
  - heat-set insert / press-fit / threaded boss: `w_boss ≥ 0.5–1.0 * OD_insert`
    (yielding `OD_boss ≈ 2.0–3.0 * OD_insert`, or follow the insert vendor's
    recommended boss OD — consistent with `dfam-fdm` `H1`). Remember to add `w_boss`
    outside the **pilot/pocket** radius, not the screw nominal shank.
  - freestanding tall bosses (`height / OD_boss > 2.0`) require radial ribs or
    gussets tied into a primary wall or floor.
- **Ribs and gussets:** target rib thickness `t_rib ≈ 0.5–0.8 * t_wall` (keeping
  `t_rib ≥ 3 * e` for structural FDM ribs; `2 * e` only for light stiffening) to
  limit localized thermal warping/shrinkage while sharing load smoothly. Span
  triangular gussets from the load application zone into the supporting wall/boss
  with `ST2` root fillets; taper outer tips gently instead of ending abruptly at
  a peak-moment station. Verify downward gusset edges satisfy `dfam-fdm` `OH1`.

## Torsion, shear, and cutouts

**ST8 — Close torsional loops and align shear webs.** Closed hollow sections
(tubes, boxes, D-sections) resist torque via shear flow around their enclosed
mean area `A_m` (Bredt-Batho):

    tau = T / (2 * A_m * t)
    theta / L = (T / (4 * G * A_m^2)) * integral(ds / t)

Torsional stiffness grows with `A_m^2` and linearly with wall thickness `t`. By
contrast, open thin-walled sections (flat bars, C-channels, U-channels, slotted
tubes) collapse to `J ≈ (1/3) * sum(L_i * t_i^3)` — losing orders of magnitude in
stiffness for the same mass. Close channels with end caps, bridge plates, or
cross-bracing ribs when carrying torque. Route transverse shear through continuous
webs in the shear plane, and avoid putting high torsional shear planes purely
parallel to XY (inter-layer shear).

**ST9 — Stress-relieve keyways, slots, and cutouts.** Square corners in shaft
keyways, D-shaft flats, spline/cross-axle sockets, snap-ring grooves, and
lightening windows are severe notch concentrators under torque and cyclic load:

- fillet every internal keyway/slot corner (`ST2`) and use rounded/obround slot
  ends rather than sharp rectangular terminations;
- orient elongated lightening cutouts parallel to primary stress paths, never
  transverse across a bending flange or tension strap;
- measure remaining hub radial wall from the **keyway corner / slot tip** to the
  hub OD — not from the circular bore radius;
- derive slot and key clearances from `ToleranceProfile` (including `slot`
  allowance for narrow FDM slots per [`docs/print-tolerances.md`](../../../../docs/print-tolerances.md))
  so toolpath corner blowout does not force-wedge the mating key and pre-stress
  the hub before service load is applied.

## Assemblies and flanges

**ST10 — Transfer multi-part loads through mechanical interlocks, not adhesive.**
Adhesives fail abruptly in peel and cleavage and vary wildly with surface prep,
layer texture, temperature, and aging. Use adhesive only to retain non-structural
parts, stop rattle, or seal gaps. Carry primary tension, shear, and torque across
part boundaries with mechanical features:

- fasteners with inserts or captive nuts (`ST4`, `ST5`),
- shear pins, locating dowels, or keyed shoulders resisting transverse load so
  fasteners carry tension instead of bending/shear, or
- interlocking dovetails, stepped rabbets, or retaining hooks (sized with
  `ToleranceProfile` fits and oriented per `ST1`/`ST3`).

**ST11 — Avoid thin unsupported flanges under bending.** Thin wide flanges,
cantilevered mounting ears, and unsupported ledges deflect excessively under bolt
preload or external force, creating prying amplification at the fastener and peak
bending stress at the flange root (`S = b * t^2 / 6` drops quadratically as `t`
shrinks). Stiffen loaded flanges by:

- deepening the section thickness `t` (most effective lever per `t^2`),
- placing triangular gussets (`ST7`) behind the ear directly aligned with the
  load vector,
- turning flat edges into L- or C-flanged rims where clearance permits, and
- moving fastener centerlines as close to the supporting web as tool/washer
  clearance allows to cut the prying moment arm.

## Documentation and governance

**ST12 — Record accepted structural deviations and safety factors.** Whenever a
geometry constraint, envelope limit, or unverified material input prevents full
compliance with `ST1`–`ST11`, record in the design artifact (or review report):

1. rule ID and exact feature location,
2. declared load case (magnitude, point of application, direction in print frame),
3. assumed material parameters (`sigma_xy`, `sigma_z`, `E_xy`, `eps_allow`),
4. computed nominal stress/strain and resulting `safety_factor`,
5. why the compliant fix was not chosen, and
6. predicted failure mode and worst-case consequence (if deferred/accepted).

Never silently reduce `safety_factor`, omit a load case, or widen an allowable
strain bound to make a failing check pass.
