---
name: material-selection
description: Tool-agnostic filament and material selection for FDM 3D-printed parts, independent of the modeling tool. Use when choosing or reviewing a filament (PLA, PETG, ABS, ASA, TPU 85A–95A or ~72D, PA, PA-GF) for a new or modified part — evaluating service temperature, creep under sustained load, UV/outdoor and chemical exposure, flexibility vs. stiffness, printer constraints (nozzle hardness, enclosure, drying), material-specific DfAM deltas, and ToleranceProfile mapping before design sign-off or export.
---

# Material Selection — FDM

A tool-agnostic procedure for picking an FDM filament from **service conditions
and load physics** before committing geometry or exporting a printable file.
Rules and property ranges live in [`references/materials.md`](references/materials.md);
falsifiable gate checks live in [`references/verification.md`](references/verification.md).
Feed the selected material's DfAM deltas forward into
[`dfam-fdm`](../dfam-fdm/SKILL.md).

## When to use

- Before modeling a new FDM-printed part (material dictates thermal margin,
  creep viability, enclosure/nozzle requirements, DfAM limits, and fit profile).
- When reviewing or changing the filament on an existing part — especially if
  operating temperature, load type, outdoor exposure, or chemical contact changed.
- When mapping an explicit filament request to an active or calibrated
  `ToleranceProfile` key before export (see [`vibe/INSTRUCTIONS.md`](../../INSTRUCTIONS.md) §5;
  routine exports default to the active profile without pausing).

Not for: resin (SLA/MSLA), SLS, or CNC-machined stock — their material grades,
anisotropy, and tolerance models differ (though `ToleranceProfile` still carries
shipped `resin_precise` and `cnc` keys for those processes).

## Inputs

Every selection is a function of these inputs. Ask rather than assume when a
safety margin, sustained load, chemical contact, or printable export depends on
an unstated input.

| Input | Meaning | Default / domain |
|---|---|---|
| `service_temp_c` | Peak and continuous operating temperature (°C), including enclosed self-heating, solar gain, and adjacent motors/electronics | Ask if above room ambient; typical indoor ambient ~20–25 °C |
| `load_type` | Dominant mechanical duty cycle | `static` / `cyclic` / `impact` / `sustained-clamp` |
| `uv_outdoor` | Direct sunlight or prolonged outdoor weathering exposure | `false` (`true` / `false`) |
| `chemical_exposure` | Contact media (oils, fuels, greases, solvents, acids/bases, cleaners, hot water/immersion) | `none` (name specific agent if present) |
| `flex_required` | Elastic compliance or shock/gasket function needed (optionally note target Shore hardness or deflection) | `false` (`true` / `false`) |
| `nozzle_hardness` | Installed extruder nozzle material | `brass` (`brass` / `hardened` — e.g. hardened steel, carbide, ruby/diamond-tipped) |
| `enclosure_available` | Enclosed print chamber (passive or actively heated), plus fume ventilation/filtration note | `false` (`true` / `false`) |
| `profile` / filament | Active `ToleranceProfile` key or requested filament name | Default to active profile (`PRINT_PROFILE` → `.env` → `fdm_standard`) and state it in the summary; ask only if an explicit filament has no matching key. Shipped keys in [`vibe_cading/print_profiles.json`](../../../vibe_cading/print_profiles.json): `fdm_standard`, `pla`, `petg`, `tpu_95a`, `tpu_72d`, `abs_asa` (material-class starting points — calibrate per machine in `local/print_profiles_user.json`), `resin_precise`, `cnc` |

Fit clearances do **not** come from material property tables — they come from
the project's tolerance model ([`docs/print-tolerances.md`](../../../docs/print-tolerances.md),
fit grades `free` / `slip` / `press`). Never hardcode clearances in geometry.

## Procedure

Work the steps in order; each step narrows the viable candidates before the
next. Rule IDs refer to [`references/materials.md`](references/materials.md).

1. **Service environment (`MAT1`, `MAT4`, `MAT6`).** Record continuous and peak
   `service_temp_c` (account for solar gain inside enclosures/vehicles and heat
   from motors, ESCs, or power electronics — not just room air), `uv_outdoor`,
   moisture/immersion, and named `chemical_exposure`. Record `nozzle_hardness`
   and `enclosure_available` (with fume-handling capability) as printer gates.
2. **Temperature, creep, UV, and chemical screen (`MAT1`, `MAT2`, `MAT4`).**
   Eliminate materials whose conservative lower-bound HDT / service temperature
   fails thermal margin (`MAT1`), whose creep/cold-flow disqualifies the stated
   `load_type` — including sustained clamps, latches, bolted preload, and motor
   mounts (`MAT2`) — or that degrade under UV, water hydrolysis, or the named
   chemicals (`MAT4`). Treat typical table ranges as screening bounds only;
   confirm the chosen spool's TDS before critical use.
3. **Mechanical load and flexibility (`MAT3`, `MAT5`).** Match the surviving
   candidates against `load_type` (`static`, `cyclic`, `impact`,
   `sustained-clamp`), stiffness vs. toughness, Z/XY layer adhesion ratio (mind
   fiber-filled anisotropy), and `flex_required` (choosing between elastomeric
   TPU 85A–95A and semi-rigid TPU ~72D).
4. **Printability and material-specific DfAM deltas (`MAT6`, `MAT8`).** Verify
   drying/hygroscopic handling, shrinkage/warping, enclosure, ventilation, bed
   adhesion/release, and nozzle wear (`hardened` required for PA-GF). Collect
   the material-specific DfAM deltas (`θ_max`, `L_bridge`, minimum wall,
   retraction, support difficulty, chamfers) and apply them inside
   [`dfam-fdm`](../dfam-fdm/SKILL.md).
5. **ToleranceProfile mapping (`MAT7`).** Map the selected filament to a
   calibrated user key (`<machine>__<material>[__<brand>]` in
   `local/print_profiles_user.json`) or a matching shipped material-class
   starting point in [`vibe_cading/print_profiles.json`](../../../vibe_cading/print_profiles.json)
   (noting the calibration caveat — shipped profiles are starting points, not
   per-machine truth). If no matching key exists (e.g. PA / PA-GF), do **not**
   let an unknown name fall back to `fdm_standard` with a warning — confirm
   with the user whether to pick an existing profile or calibrate one with
   [`vibe_cading/tools/calibrate.py`](../../../vibe_cading/tools/calibrate.py).
6. **Verify (before locking material or exporting).** Run checks `MC1`–`MC4` in
   [`references/verification.md`](references/verification.md). Each check states
   its falsifier and starts with a positive control — a check that cannot fail
   is not a check.

## Output

Report the following in the design artifact or review summary:

1. **Confirmed inputs** — all input fields above, explicitly flagging which
   values were user-supplied vs. assumed defaults.
2. **Selection decision** — chosen material (with formulation qualifier, e.g.
   `TPU 95A`, `PA12-GF20`, `ASA`) and rejected candidates with the disqualifying
   `MAT` rule ID and reason.
3. **Printer & handling requirements** — `nozzle_hardness`, enclosure/chamber
   and fume handling, drying schedule/dry-box feed, and bed-adhesion/release
   prep.
4. **DfAM deltas passed to `dfam-fdm`** — adjusted `θ_max`, `L_bridge`, wall /
   retraction / support constraints, orientation notes (Z/XY anisotropy), and
   hardware notes (inserts/washers/crush sleeves if applicable).
5. **ToleranceProfile mapping** — exact profile key, source (`shipped` /
   `user-calibrated` / `uncalibrated — confirm or calibrate before export`), and
   post-print conditioning note if hygroscopic (PA / PA-GF).
6. **Verification summary (`MC1`–`MC4`)** — thermal/data source (typical range
   vs. spool TDS), positive-control result per check, candidate result per
   check, and disposition of any deviation with reason.
