# Material selection rules and reference table

Tool-neutral. Inputs (`service_temp_c`, `load_type`, `uv_outdoor`,
`chemical_exposure`, `flex_required`, `nozzle_hardness`, `enclosure_available`,
`profile`) are defined in [`../SKILL.md`](../SKILL.md) § Inputs.

> **Typical datasheet ranges — NOT guaranteed values.** Every `T_g`, HDT,
> shrinkage, drying, and Z/XY adhesion figure below is a **typical range**
> across commercial FDM formulations, not a guaranteed specification. Actual
> performance shifts substantially with polymer grade, additives, pigment,
> crystallinity, moisture conditioning, nozzle/bed/chamber temperatures, cooling
> fan, print speed, layer height, wall count, and infill. Check the specific
> spool's technical datasheet (TDS) and print a coupon before committing a
> safety-critical, high-temperature, or precision-fit part.

## Comparison table

`HDT` lists typical heat deflection temperature at **0.45 MPa** (low load,
housings/covers) and **1.8 MPa** (higher load, structural brackets). For
semi-crystalline polymers (PA, PA-GF), FDM crystallinity is often lower than
injection-molded test bars, so real printed HDT can fall below molded TDS
numbers. Moisture conditioning lowers effective `T_g` and HDT in PA/PA-GF.

| Material | `T_g` (typ., °C) | HDT 0.45 / 1.8 MPa (typ., °C) | Creep / sustained load | Z/XY adhesion (typ. tensile ratio) | Impact vs. stiffness | UV / outdoor | Chemical notes (typ.) | Hygroscopic / drying (typ.) | Shrinkage / enclosure | Default `ToleranceProfile` mapping |
|---|---|---|---|---|---|---|---|---|---|---|
| **PLA** (unannealed) | 55–65 | 50–60 / 48–55 | **High** (cold-flows even at room temp; relaxes clamps) | 0.30–0.60 (brittle break) | High stiffness, low impact (brittle) | Poor–fair (yellows, embrittles; softens in sun) | Fair: brief alcohols/dilute acids/oils. Poor: acetone, esters, strong bases, warm water/steam | Low–mod. (45–50 °C, 4–6 h if stale) | ~0.2–0.5%, open frame OK | `pla` / `fdm_standard` (shipped starting point; calibrate `<machine>__pla`) |
| **PETG** | 75–85 | 68–75 / 60–68 | Moderate (better than PLA; relaxes at warm preload) | 0.50–0.75 (high when fan is restrained) | Moderate stiffness, good toughness (ductile) | Fair–good (moisture stable; UV degrades slowly) | Good: water, alcohols, dilute acids/bases, most oils. Poor: acetone/ketones, chlorinated solvents, hot caustics | Moderate (60–65 °C, 4–6 h; strings wet) | ~0.3–0.6%, open frame OK | `petg` (shipped starting point; calibrate `<machine>__petg`) |
| **ABS** | 100–110 | 90–100 / 80–90 | Low–moderate at ambient | 0.40–0.70 (chamber-temp critical) | Moderate stiffness, high impact (tough) | **Poor** (chalks & embrittles in UV) | Good: water, dilute acids/bases, alcohols. Poor: **acetone**, ketones, esters, aromatics, some fuels/cleaners | Low–mod. (65–75 °C, 4–6 h) | ~0.6–1.2%, **enclosure required** (+ fume venting) | `abs_asa` (shipped small/medium-bore starting point; large-span shrink in slicer XY scaling; calibrate `<machine>__abs`) |
| **ASA** | 95–105 | 90–100 / 80–90 | Low–moderate at ambient | 0.40–0.70 (chamber-temp critical) | Moderate stiffness, high impact (tough) | **Excellent** (UV-stabilized rubber phase) | Good: water, salts, dilute acids/bases, aliphatic oils. Poor: **acetone**, ketones, esters, aromatics | Low–mod. (65–75 °C, 4–6 h) | ~0.5–1.0%, **enclosure required** (+ fume venting) | `abs_asa` (shipped small/medium-bore starting point; large-span shrink in slicer XY scaling; calibrate `<machine>__asa`) |
| **TPU (flexible, 85A–95A)** | −40 to −15 *(elastomer — not upper limit)* | N/A *(elastomer; typ. service limit ~60–80 °C, check TDS)* | Mod.–high compression set (not for rigid bolt preload) | 0.70–0.95 (very strong if dry) | Very low stiffness (elastomeric), extreme impact/tear resistance | Fair–good (aliphatic best; aromatic yellows) | Very good: oils, greases, aliphatic fuels, ozone. Ester grades hydrolyze in hot water; ether resists hydrolysis. Poor: polar solvents, strong acids/bases | High (50–60 °C, 4–8 h; dry-box feed) | ~0.5–1.0%, open frame OK (direct-drive preferred) | `tpu_95a` (shipped starting point; calibrate `<machine>__tpu95a`) |
| **TPU (rigid, ~72D)** | Formulation-dependent *(two-phase — check TDS)* | ~55–85 / grade-dependent *(check TDS)* | Moderate (better than 85A–95A; still creeps vs. ABS/PA-GF) | 0.70–0.90 (very strong if dry) | Low–mod. stiffness (semi-rigid), very high impact resistance | Fair–good (grade-dependent) | Same family as 85A–95A (oils/greases/fuels good; check ester vs. ether hydrolysis and strong solvents) | High (55–65 °C, 4–8 h; dry-box feed) | ~0.5–1.0%, open frame OK | `tpu_72d` (shipped starting point; calibrate `<machine>__tpu72d` via `ProfileCalibrationGauge`) |
| **PA (Nylon, unfilled)** | 45–60 dry *(lower when wet)* | PA12: 100–130 / 50–60; PA6: 150–180 / 60–80 *(dry molded typ.; lower printed/wet)* | Low–mod. dry; **increases when moisture-conditioned** (PA6 > PA12) | 0.50–0.80 (collapses if wet or drafted) | Dry: mod. stiff, notch-sensitive. Wet: lower stiffness, **high impact** | Poor–fair unstabilized (black/UV grades better) | Very good: oils, greases, fuels, hydrocarbons, alkalis. Poor: strong acids, phenols, oxidizers. Absorbs water (swells) | **Very high** (75–85 °C, 6–12 h; print from dry box) | ~1.0–2.5%, **enclosure required** (+ PA bed adhesive) | No shipped key — calibrate user key (`<machine>__pa12` / `__pa6`) |
| **PA-GF (15–30% GF)** | 50–65 dry *(PA matrix; lower wet)* | ~140–200 / ~100–170 *(dry, matrix/GF% dependent; check TDS)* | **Very low** (best structural retention; watch wet matrix) | **0.30–0.55** (fibers stay in XY; higher anisotropy) | **High stiffness** (XY), mod. impact (less ductile than wet PA) | Poor–fair unstabilized (fibers may bloom on weathering) | Same PA matrix: strong vs. oils/fuels/alkalis; weak vs. strong acids/phenols; swells less than unfilled PA6 | **Very high** (75–85 °C, 6–12 h; print from dry box) | ~0.2–0.6% XY, **enclosure strongly rec.**, **hardened nozzle req.** | No shipped key — calibrate user key (`<machine>__pa_gf`) |

---

## Rules

### Thermal, creep, and mechanical rules

**MAT1 — Size against conservative thermal bounds, not room ambient.**
Treat `T_g` and HDT as typical ranges, not guarantees. Estimate peak and
continuous `service_temp_c` including enclosed electronics self-heating,
motor/ESC conduction, and solar gain (sunlit vehicle interiors and dark outdoor
housings routinely exceed 60–70 °C even on mild days). Use HDT @ 1.8 MPa for
loaded brackets and HDT @ 0.45 MPa for lightly loaded housings, derated from the
*lower bound* of the range — never pick a filament whose lower-bound limit lacks
headroom above `service_temp_c`.
- **PLA heat-deflection ban:** Do **not** specify unannealed PLA near motors,
  RC drivetrains, ESCs, power supplies, sunlit enclosures, or vehicle interiors.
  Switch to PETG (moderate warmth), ABS/ASA, or PA/PA-GF.
- **Elastomeric TPU exception:** Shore 85A–95A TPU has a sub-zero `T_g` (it is
  already above `T_g` at room temperature); never apply a rigid-plastic
  `service_temp_c ≤ T_g` rule to it. Screen against its TDS continuous-use
  temperature and compression-set limit instead.
- **Semi-crystalline PA / PA-GF nuance:** Unlike amorphous PLA/ABS/ASA, PA HDT
  can sit far above `T_g` when dry and crystalline — but FDM prints are often
  less crystalline than molded test bars, and moisture drops effective `T_g` and
  HDT. Derate accordingly for warm or humid service.

**MAT2 — Match creep and cold-flow resistance to `load_type`.**
Short-duration static strength says little about a joint held under load for
days or months. Classify clamps, spring latches, bolted joints, press-fit
collars, and motor mounts as `sustained-clamp`.
- **PLA cold-flow ban:** Do **not** use PLA for sustained clamping, constant-preload
  latches, motor mounts, or bolted joints relying on plastic clamp retention —
  PLA relaxes and creeps even at ambient temperature (accelerating steeply as
  temperature approaches ~40–50 °C).
- **Moderate-creep caution (PETG, unfilled PA conditioned, TPU ~72D):** Acceptable
  for light clips, snap-fits, and brackets with modest preload; add metal
  washers, sleeves, or heat-set inserts (see [`dfam-fdm` `H1`](../../dfam-fdm/references/rules.md))
  if bolts must hold torque, and avoid high continuous stress near the thermal
  ceiling.
- **Compression-set caution (TPU 85A–95A):** Elastomeric TPU springs back from
  brief impacts, not continuous clamping — use it for gaskets, bumpers, boots,
  and vibration isolation, never for rigid torque or bolt-preload retention.
- **Best structural retention (ABS/ASA, PA-GF):** Preferred for bolted housings
  and motor mounts (`PA-GF` highest stiffness and lowest creep; still distribute
  bolt-head bearing load with metal washers/inserts to protect the polymer
  matrix from local crushing).

**MAT3 — Account for Z/XY layer adhesion and impact vs. stiffness.**
FDM parts are strongly anisotropic; Z tensile strength is a fraction of XY
strength (typical ratios are in the comparison table above). Orient primary
tension, bending, and snap-fit strain in XY per [`dfam-fdm` `S1`–`S2`](../../dfam-fdm/references/rules.md).
- **Fiber-fill anisotropy warning (PA-GF):** Glass fibers orient along the
  extrusion bead (XY) and do not cross layer boundaries. PA-GF raises XY
  stiffness and strength sharply, yet its **Z/XY ratio is typically lower**
  than unfilled PA (`0.30–0.55` vs. `0.50–0.80`). Never route a cantilever or
  motor-mount bending load so it peels PA-GF layers apart in Z.
- **Impact vs. stiffness pairing:** Brittle high-modulus PLA shatters under
  shock or large snap-fit deflection (`impact` / cyclic flexure → prefer PETG,
  ABS/ASA, TPU ~72D, or moisture-conditioned PA). Unfilled PA behaves differently
  dry (stiffer, notch-sensitive) vs. conditioned (more ductile, high impact);
  evaluate both states if service humidity swings.

**MAT4 — Screen UV, outdoor weathering, and chemical compatibility.**
- **UV / outdoor (`uv_outdoor = true`):** Reject unstabilized PLA, ABS, and
  unstabilized PA for exposed outdoor parts. Choose **ASA** for rigid weathered
  housings/brackets; for flexible outdoor parts select an **aliphatic** (UV-resistant)
  TPU or verify the spool TDS; for nylon specify UV-stabilized (typically black)
  grades and expect surface fiber bloom on PA-GF.
- **Chemical exposure:** Match the *specific* agent, concentration, and
  temperature — broad family labels hide failures:
  - *Acetone, ketones, esters, aromatic solvents:* attack/dissolve ABS and ASA,
    and stress-crack or soften PETG.
  - *Oils, greases, aliphatic fuels, hydrocarbons:* favor PA, PA-GF, and TPU;
    screen ABS/ASA carefully for swelling or stress-cracking.
  - *Hot water / steam / high humidity:* ester-based TPU hydrolyzes over time
    (pick ether-based TPU); PLA degrades slowly; PA6 absorbs more water and
    swells more than PA12 (causing dimensional drift and lower stiffness).
  - *Strong acids / phenols / oxidizers:* attack PA and PA-GF.

**MAT5 — Separate elastomeric TPU (85A–95A) from semi-rigid TPU (~72D).**
Shore scale letters (`A` vs. `D`) mark different hardness regimes; do not treat
"TPU" as one material.
- **Flexible TPU (85A–95A):** gaskets, seals, shock pads, grippers, cable
  boots, living flex zones, abrasion sleeves. Not suitable for rigid structural
  arms, precise slip bearings, or clamped torque paths.
- **Rigid / semi-rigid TPU (~72D):** extreme-impact hubs, skid plates, bumper
  brackets, tough non-brittle housings, and thick snap-fits where brittle PLA
  shatters. Still significantly more compliant than ABS, PA, or PA-GF under
  high bending loads and torque; verify deflection rather than assuming rigid
  behavior.

### Printability, tolerances, and DfAM delta rules

**MAT6 — Enforce drying, shrinkage/enclosure, ventilation, and hardware gates.**
- **Nozzle wear (PA-GF):** Abrasive glass fibers rapidly erode brass nozzles,
  widening extrusion orifice and degrading fit accuracy mid-print. Require
  `nozzle_hardness == hardened` (hardened steel, carbide, ruby/diamond-tipped)
  for PA-GF and any other fiber- or mineral-filled filament.
- **Moisture & drying:** PA and PA-GF **must** be thoroughly dried before
  printing (typically 75–85 °C for 6–12 h, per spool TDS) and fed directly from
  a dry box — absorbed water flashes to steam in the nozzle, wrecking surface
  finish and Z adhesion. Dry TPU before printing (50–60 °C / 55–65 °C, 4–8 h)
  and PETG if stringing or popping (60–65 °C, 4–6 h). Account for PA/PA-GF
  post-print moisture equilibration (dimensional growth is grade-dependent,
  higher for PA6 than PA12).
- **Shrinkage, warping & enclosure:** ABS, ASA, and PA require an enclosed
  chamber (`enclosure_available == true`) to prevent corner lifting and
  inter-layer splitting; PA-GF warps much less in XY than unfilled PA but still
  strongly benefits from an enclosure to keep Z bonding reliable and block
  drafts. Provide fume ventilation/filtration for styrene/VOC emissions
  (ABS/ASA) and high-temperature printing (PA/PA-GF).
- **Bed adhesion & release:** PA/PA-GF need a dedicated PA bed adhesive (e.g.
  PVA-based) to prevent lifting *and* protect the build surface. PETG and TPU
  can bond *too* aggressively to smooth PEI or glass — use a textured sheet or
  thin release layer (e.g. glue stick) so removal does not tear the plate.

**MAT7 — Map the filament to a `ToleranceProfile` — never hardcode clearances.**
Every fit clearance (`free`, `slip`, `press` across `radial`, `axial`, `slot`)
comes from [`ToleranceProfile`](../../../../docs/print-tolerances.md), loaded via
[`vibe_cading/print_settings.py`](../../../../vibe_cading/print_settings.py).
- **Shipped keys in [`vibe_cading/print_profiles.json`](../../../../vibe_cading/print_profiles.json):**
  - *Process baselines:* `fdm_standard` (generic FDM / PLA baseline),
    `resin_precise` (SLA/MSLA resin — **not** for FDM), and `cnc`
    (machined — **not** for FDM).
  - *FDM material-class starting points (calibration caveat applies):*
    `pla` (explicit PLA preset matching `fdm_standard`), `petg` (looser PETG
    starting point for stringing/ooze), `abs_asa` (enclosed ABS/ASA starting
    point for small-to-medium bores), `tpu_95a` (elastomeric flexible TPU
    85A–95A), and `tpu_72d` (semi-rigid TPU ~72D).
- **Calibration caveat (all shipped FDM material profiles):** Shipped material
  keys are **material-class starting points**, not per-machine calibrated truth.
  For precision fits or production prints, print `ProfileCalibrationGauge` and
  calibrate a machine-specific `<machine>__<material>[__<brand>]` key in
  `local/print_profiles_user.json` using
  [`vibe_cading/tools/calibrate.py`](../../../../vibe_cading/tools/calibrate.py)
  (see [`docs/print-tolerances.md`](../../../../docs/print-tolerances.md) §3–§4):
  - For **ABS / ASA**, `abs_asa` covers small-to-medium local bore shrinkage;
    bulk large-span thermal shrinkage belongs in slicer XY scaling compensation
    rather than `ToleranceProfile` radial inflation.
  - Compliant filaments such as **TPU 85A–95A** and **TPU ~72D** benefit from
    calibrating all three radial grades (`press`, `slip`, `free`) on the target
    extruder/spool.
- **No shipped key for PA or PA-GF.** Create and calibrate a user key following
  the `<machine>__<material>[__<brand>]` convention in
  `local/print_profiles_user.json` (e.g. `<machine>__pa12`, `<machine>__pa6`,
  `<machine>__pa_gf`), checking dimensional shrinkage on large mating spans and
  verifying precision fits *after* moisture equilibration if parts operate in
  humid or wet conditions.
- **Surface-not-seed reminder:** A fresh user key in `local/print_profiles_user.json`
  does **not** inherit siblings (such as `slip.slot` or `axial`) from shipped
  profiles — restate any needed floor explicitly (see
  [`docs/print-tolerances.md`](../../../../docs/print-tolerances.md) §5).
- **Never rely on fallback:** If the requested filament has no matching
  profile key (e.g. PA / PA-GF without a user entry, or a typo'd name), stop
  and ask whether to select a listed profile or calibrate one rather than
  letting an unknown name fall back to `fdm_standard` with a warning.

**MAT8 — Pass material-specific DfAM deltas to `dfam-fdm`.**
The defaults in [`dfam-fdm`](../../dfam-fdm/SKILL.md) (`θ_max` = 45°,
`L_bridge` = 10 mm, walls ≥ `2e`, floors ≥ `4h`) are PLA-calibrated baselines.
Adjust them as follows before running geometry checks:

| Material | Key DfAM deltas relative to `dfam-fdm` defaults |
|---|---|
| **TPU (flexible 85A–95A)** | **Overhangs:** tighten `θ_max` (~30–40° from vertical; soft beads sag under drag). **Bridges:** shorten `L_bridge` (≤ 5 mm; stretchy strands droop instead of pulling taut). **Min walls / pins:** thicken structural walls above `2e` (typically ≥ 3–4 `e`) and avoid tall thin pins/ribs that buckle sideways under nozzle drag. **Retraction / travel:** use minimal or zero retraction (direct-drive preferred) — eliminate long cross-void jumps, detached islands, and fine fins to avoid stringing/jams. **Supports & gaps:** supports are **very hard to remove** (Z/XY fusion ~0.70–0.95) — design strictly support-free (`O1`, `O3`, chamfers) and widen/avoid tight print-in-place gaps (`F2`) unless tested via coupon. |
| **TPU (rigid ~72D)** | Bridges, overhangs, and thin walls print more reliably than 85A–95A, yet still favor direct-drive, low retraction, conservative bridges, and support-free geometry (strong self-fusion makes supports difficult to strip). |
| **PA-GF** | **Nozzle wear:** `hardened` nozzle mandatory (`MAT6`). **Chamfers & edges:** keep downward edges as chamfers (`OH2`, often tighter ~35–45° with low fan) and add generous XY fillets (`S3`) on stressed internal corners; add slightly larger bed-edge chamfers (`B1`/`B2`) to avoid sharp fibrous brim ridges *(avoid inhaling dust if sanding)*. **Drying & bed:** pre-dry + dry-box feed; warm enclosure, brims/mouse ears (`B3`), and PA bed adhesive. **Features & hardware:** matte fiber surface blurs fine text (`M4`) and weakens sharp tiny pins (`M3`); prefer heat-set inserts (`H1`) and metal washers over bare self-tapping threads (`H3`) for repeated assembly. **Z orientation:** keep bending/tension strictly in XY (`S1`/`S2`, `MAT3`). |
| **PA (unfilled)** | **Overhangs/bridges:** tighten `θ_max` (~35–40°) and `L_bridge` (~5–8 mm) because part cooling is reduced; avoid downward counterbores (`OH5`). **Warp control:** round vertical outer corners, keep wall thickness uniform, and add mouse ears/brims (`B3`). Account for post-print moisture swell on tight fits. |
| **ABS / ASA** | **Overhangs/bridges:** slightly tighter `θ_max` (~35–45°) and `L_bridge` (~6–8 mm) due to reduced cooling in warm chambers. **Warp control:** round outer corners, avoid oversized solid blocks, and add mouse ears/brims (`B3`). Supports separate cleanly when tuned (or use compatible breakaway/soluble interface). |
| **PETG** | **Overhangs/bridges:** slightly tighter `θ_max` (~35–45°) and `L_bridge` (~6–8 mm) to preserve Z bond without excessive cooling. **Supports & gaps:** stringing/self-fusion makes slicer supports and tight `F2` gaps stick harder than PLA — use the `petg` profile (`MAT7`) rather than ad-hoc offsets. **Bed release:** textured plate or release layer on smooth PEI/glass. |
| **PLA** | Baseline for `dfam-fdm` defaults (`θ_max` = 45° often handles 50–60° cooled; `L_bridge` = 10 mm). **Hard bans:** no sustained clamping/preload (`MAT2`) and no heat-adjacent/motor/car-interior placement (`MAT1`). Respect brittle low-strain limits on snap-fits (`S2`). |
