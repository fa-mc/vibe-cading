# Structural Integrity verification

Tool-neutral checks to run before export or design sign-off. `SC1`–`SC4` operate
on the exact B-rep solid (or analytically derived section data from cross-section
slices); `SC5` evaluates print-frame orientation and assembly kinematics via rigid
transforms and boolean intersection volumes. Stack adapters show concrete idioms.

Every check below follows two non-negotiable rules:

- **State the falsifier.** Each check states the achievable result that means the
  part fails. A check with no achievable failing result is not evidence.
- **Positive control first.** Before trusting any "pass" or "nothing found"
  result, run the check on a body known to contain the defect and confirm it
  reports the defect. A mis-oriented plane or wrong sign convention looks
  identical to a clean part otherwise. The controls listed are the minimum.

All orientation checks use the **print frame**: build direction `+Z`, flat bed
face at `Z = 0` (the part's minimum Z).

Not every rule maps to a standalone geometric probe: material creep / temperature
selection (`ST5`), infill-vs-shell slicing choices (`ST6`), adhesive policy
(`ST10`), and deviation records (`ST12`) are reviewed explicitly against their
rules alongside the measured checks below.

## SC1 — Cross-section minimum ligament & section-modulus check (rules ST1, ST4, ST6, ST8, ST11)

Sweep planar cross-sections perpendicular to each primary load, bending, or
torsion axis across the **full loaded span** — do not hand-pick a flattering
mid-span station. Use a uniform sweep step `≤ min(smallest_feature_thickness, 2 mm)`
and add explicit stations at every hole centerline, keyway, slot end, fillet
tangent, and thickness step.

At each station, compute from the 2D section region(s):

- net solid area `A` and minimum continuous ligament width,
- centroid, principal area moments `I_x`, `I_y`, extreme fiber distance `c`, and
  elastic section modulus `Z = I / c`,
- for torsional sections: classify **closed** vs. **open** (presence of any gap or
  longitudinal slit breaks the closed loop). For closed loops measure enclosed
  mean area `A_m` and minimum loop wall `t`; for open sections compute open
  Saint-Venant `J ≈ (1/3) * sum(L_i * t_i^3)`.

Rank all stations and inspect the worst (minimum `A`, minimum `Z`, minimum
ligament, minimum `A_m * t` or `J`). Evaluate nominal stresses against
`sigma_dir / safety_factor`, using `sigma_z` whenever the section normal has a
significant `+Z` component (layer-separating plane).

- **Falsifier:** worst-station nominal stress (`F / A + M / Z`, or torsional `tau`)
  exceeds `sigma_dir / safety_factor`; net continuous ligament falls below
  minimum solid wall (`2e` non-structural, or `wall_loops * e` required perimeter
  depth per `ST6`); or an open section is evaluated with closed-tube torsion
  formulas.
- **Positive controls:**
  - A `10 × 10 mm` solid bar with a `2 mm`-deep × `1 mm`-wide transverse groove
    cut off-center reports `8.0 mm` ligament and `Z = 106.67 mm³` (`0.64×` the
    nominal `166.67 mm³`) at the groove station — catching a defect a mid-span
    slice misses.
  - A thin-walled hollow tube with a `0.5 mm` longitudinal slit fails the
    closed-loop classification and switches from Bredt-Batho (`∝ A_m^2 * t`) to
    open-section (`∝ t^3`).

## SC2 — Sharp internal-corner & stress-riser audit (rules ST2, ST9)

Enumerate every concave (re-entrant) edge on the solid — edges shared by adjacent
faces whose interior dihedral angle is `< 180°` — along loaded transitions:
cantilever roots, rib-to-wall junctions, boss bases, flange roots, keyway corners,
and cutout/slot ends. For each concave edge:

- determine the transition radius `r` (an intersection of two flat planes has
  `r = 0.0 mm`);
- pair it with the governing local thickness `t` of the stressed wall, rib, or
  boss entering the corner;
- compute `r / t`.

Flag any square/unfilleted keyway, slot termination, or loaded internal edge.
Exclude only unstressed cosmetic corners or downward-facing edges deliberately
chamfered for `dfam-fdm` `OH2`/`B2` (documenting the chamfer and `ST12` margin).

- **Falsifier:** any concave edge on a loaded root, rib junction, boss base,
  keyway, or slot end with `r = 0` or `r / t < 0.25` (or below a stricter project
  floor such as `0.5` for brittle PLA) that is not recorded under `ST12`.
- **Positive controls:**
  - An L-bracket with an unfilleted 90° internal root reports `r = 0.0 mm`
    (`r / t = 0.0`, fails); adding a `1.5 mm` root fillet to a `3.0 mm` wall
    reports `r / t = 0.50` (passes).
  - A shaft hub with a rectangular keyway reports its internal concave corners at
    `r = 0.0 mm` (fails); filleting those corners clears the flag.

## SC3 — Cantilever deflection & peak-strain analytical check (rules ST3, ST11)

For every snap-fit arm, retaining clip, living hinge, or thin cantilevered flange,
extract **measured** geometry directly from the built solid (do not trust input
parameters alone — cutters or chamfers can silently thin a root):

- effective root thickness `t` (narrowest section near the root tangent),
- tip thickness `t_tip` and width `b` (noting any taper profile),
- free bending length `L` from effective root tangent to the actual contact point,
- required working deflection `y` (from the mating part's engagement geometry
  with `ToleranceProfile` clearances applied),
- arm longitudinal axis relative to print-frame `+Z`.

Compute `eps_max` using the matching formula from `ST3` (`1.5 * t * y / L^2`
uniform rectangular; `0.92 * t * y / L^2` linear `t_tip = 0.5 * t`;
`0.75 * t * y / L^2` parabolic constant-strain; `1.0 * t * y / L^2` ideal
triangular width) and tip force `F`. State explicitly whether `eps_allow` already
includes cyclic derating and `safety_factor` so margins are neither omitted nor
double-counted. Flag `y / L > 0.1` as outside linear Euler-Bernoulli validity
(requiring nonlinear analysis or a physical coupon).

- **Falsifier:** `eps_max * safety_factor > eps_allow` (using un-derated `eps_allow`
  without double-counting `safety_factor`), OR beam length is oriented predominantly along `+Z`
  (inter-layer bending), OR `t` at the actual built root is thinner than the
  parameter used in the hand calculation.
- **Positive controls:**
  - A uniform PLA cantilever (`L = 10 mm`, `t = 2.0 mm`, `y = 1.0 mm`) computes
    `eps_max = 0.030` (`3.0%`), failing `eps_allow = 0.015` (`1.5%`); increasing
    `L` to `20 mm` drops `eps_max` to `0.0075` (`0.75%`, passes at `SF = 2.0`
    since `0.0075 * 2.0 = 0.015`).
  - Rotating the passing `20 mm` arm so its length runs along `+Z` fails the
    orientation clause even though the scalar strain formula is unchanged.

## SC4 — Fastener edge-distance & boss-wall check (rules ST4, ST5, ST7)

Enumerate every hole, slot, counterbore, hex-nut pocket, and insert bore (checking
circular holes **and** non-circular pockets / teardrop apexes). Measure:

1. **Minimum edge ligament `L_s`** from the outermost point of the void (circle
   rim, hex vertex, or horizontal teardrop `+Z` apex at `r * sqrt(2)`) to the
   nearest outer boundary, giving effective edge distance `e_d = L_s + d_h / 2`.
2. **Minimum center-to-center pitch `p`** between adjacent holes.
3. **Boss annular radial wall `w_boss = (OD_boss - ID_pocket) / 2`** around every
   boss, press-fit bore, or heat-set insert pocket.
4. **Bearing, tear-out, net-tension, and pull-out stresses** per `ST4` under the
   declared shear `V` and axial load `P`.
5. **Tolerance provenance:** confirm every modeled clearance traces to
   `ToleranceProfile` ([`docs/print-tolerances.md`](../../../../docs/print-tolerances.md)),
   not a bare numeric literal.

- **Falsifier:** `L_s < 1.5 * d_h` (`e_d < 2.0 * d_h`) without an `ST12` record
  (or `< 1.0 * d_h` unconditionally on a loaded fastener); pitch `p < 3.0 * d_h`;
  `w_boss < 0.5 * OD_insert` on an insert/press boss (or `< max(3e, 0.5 * ID)` on
  an unloaded locating boss); any calculated bearing, tear-out, net-tension, or
  pull-out stress `> sigma_allow` (or `tau_allow`); or a hardcoded clearance
  literal with no tolerance-profile source.
- **Positive controls:**
  - An M3 clearance hole sized from `ToleranceProfile` (`d_h = 3.2 + 2 * free.radial`,
    equal to `3.50 mm` under `fdm_standard` per
    [`docs/print-tolerances.md`](../../../../docs/print-tolerances.md)) centered
    `4.0 mm` from a free edge reports `L_s = 2.25 mm` (`0.64 * d_h`,
    `e_d / d_h = 1.14`, fails); relocating the center to `7.5 mm` reports
    `L_s = 5.75 mm` (`1.64 * d_h`, `e_d / d_h = 2.14`, passes).
  - An M3 heat-set insert pocket (`4.4 mm` top bore for a `5.0 mm` OD insert) inside a `6.0 mm` OD boss
    reports `w_boss = 0.80 mm` (`0.16 * 5.0`, fails); growing the boss to `9.4 mm`
    reports `w_boss = 2.50 mm` (`0.50 * 5.0`, passes).
  - A horizontal teardrop bore placed near a `+Z` top edge flags the reduced
    apex ligament measured from `r * sqrt(2)`, catching a thinning defect missed
    by measuring from the circle crown `r`.

## SC5 — Kinematic / load-axis check (rules ST1, ST3, ST8, ST10)

Validate load transfer *functionally*, never from silhouette or static shape
(see vibe-cading [`vibe/INSTRUCTIONS.md`](../../../INSTRUCTIONS.md) §4,
*Functional Claims Need Kinematic Evidence*):

1. **Print-frame load-axis angle:** transform the part into the print frame (`+Z`
   build direction, bed at `Z = 0`). For every primary load case, compute the
   angle `alpha` between `+Z` and the normal-stress fiber axis (tension axis or
   bending longitudinal fiber axis — not the transverse force vector) or shear
   plane normal. Check projected inter-layer stress against `sigma_z / safety_factor`.
2. **Mechanical interlock kinematics:** for multi-part joints, snap-fits, keys,
   and rabbets, compute boolean intersection volume between mating solids:
   - at the **seated** position: expect `≈ 0` (except deliberate calibrated
     `press`-grade interference);
   - stepped incrementally along the **release / load-transfer** axis: expect
     `> 0` interference proving a solid mechanical stop carries the load (not
     friction or adhesive alone).

- **Falsifier:** projected inter-layer stress exceeds `sigma_z / safety_factor`
  with no load-bypassing hardware or `ST12` record; OR seated intersection volume
  is unexpectedly `> 0` (pre-stressing/wedging the joint); OR release/load-path
  intersection volume stays `≈ 0` (no mechanical engagement).
- **Positive controls:**
  - A vertical cantilever hook whose beam length lies along `+Z` reports
    `alpha = 0°` (inter-layer bending fiber, fails `ST1`/`ST3`); rotating the hook
    flat into XY reports `alpha = 90°` (in-plane filament bending, passes).
  - A snap-fit keeper modeled `0.5 mm` short of the hook barb reports `0.0 mm³`
    interference along the removal path (fails mechanical engagement); a
    properly overlapping keeper reports `> 0 mm³` during disengagement and
    `≈ 0 mm³` seated.

## Reporting

For each check, report:

- parameters used (`sigma_xy`, `sigma_z`, `E_xy`, `eps_allow`, `n`, `e`, `h`,
  `wall_loops`, material, `safety_factor`, print-frame transform, load case),
- the positive-control result proving the check can fail,
- the measured result on the part (naming the worst station or edge found by
  sweeping, never a hand-picked station), and
- disposition of each finding (`fixed by STx` / `accepted deviation per ST12`
  with margin and reason).
