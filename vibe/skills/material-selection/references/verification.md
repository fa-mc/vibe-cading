# Material selection verification

Tool-neutral checks to run before locking a material choice or exporting a
printable part. Property ranges and rule IDs refer to
[`materials.md`](materials.md); inputs are defined in
[`../SKILL.md`](../SKILL.md) § Inputs.

Every check follows the same two rules as
[`dfam-fdm` verification](../../dfam-fdm/references/verification.md) (and
[`vibe/INSTRUCTIONS.md`](../../../INSTRUCTIONS.md) §3):

- **State the falsifier.** Each check names the achievable result that means the
  material selection fails. A check with no achievable failing result is not
  evidence.
- **Positive control first.** Before trusting a check's "pass" or "nothing
  flagged", run it on a known-failing candidate/input combination and confirm
  the check flags or rejects it. The controls listed below are the minimum.

## MC1 — Thermal margin check vs. `T_g` / HDT (rule `MAT1`)

Verify the chosen material has positive thermal headroom against the real
operating temperature:

1. Record the basis for `service_temp_c` (peak and continuous): ambient alone is
   invalid when the part sits near motors/ESCs, power electronics, heaters,
   enclosed bays, or sunlit outdoor/vehicle interiors.
2. Select the governing lower-bound thermal limit (`T_limit_low`) from the
   **spool's TDS** if available, otherwise the lower bound of the typical range
   in [`materials.md`](materials.md):
   - lightly loaded housing/cover → HDT @ 0.45 MPa (lower bound);
   - load-bearing bracket/clamp → HDT @ 1.8 MPa (lower bound);
   - elastomeric TPU (85A–95A) → TDS continuous-use / compression-set limit
     (never `T_g`, which is sub-zero);
   - wet or humid PA / PA-GF → moisture-conditioned value (not dry-as-molded),
     with note that printed crystallinity may trail molded bars.
3. Apply a conservative margin `ΔT_margin` (default ≥ 15 °C when screening
   from typical table ranges; narrow only when justified by spool TDS + known
   duty cycle + coupon test).

Check:

    service_temp_c <= T_limit_low - ΔT_margin

- **Falsifier:** `service_temp_c > T_limit_low - ΔT_margin`; OR `service_temp_c`
  lacks a heat-source/solar-gain basis where one applies (e.g. "25 °C ambient"
  cited for a motor mount or car interior); OR sub-zero `T_g` on elastomeric TPU
  85A–95A is compared as an upper thermal limit; OR dry-only PA/PA-GF data is
  cited for hot wet service.
- **Positive controls:**
  - Unannealed PLA evaluated for a sunlit car-interior housing (HDT @ 0.45 MPa
    lower bound 50 °C, `ΔT_margin` = 15 °C → ceiling 35 °C vs. `service_temp_c`
    = 60 °C) or a warm load-bearing motor mount (HDT @ 1.8 MPa lower bound
    48 °C, `ΔT_margin` = 15 °C → ceiling 33 °C vs. `service_temp_c` = 45 °C)
    **must fail**.
  - TPU 85A (`T_g` ~−40 °C) routed through a rigid `service_temp_c <= T_g` test
    **must be flagged as an invalid thermal metric** rather than silently
    passing or rejecting on a meaningless glass-transition value.
  - PA6 evaluated for hot wet engine-bay splash service using only a dry
    0.45 MPa HDT figure **must be flagged** for missing moisture derating /
    load-state match.

## MC2 — Sustained-load creep gate (rules `MAT2`, `MAT3`)

Check every load-bearing feature (clamps, spring latches, bolted joints,
press-fit collars, motor mounts, constant-torque hubs) against `load_type`,
`service_temp_c`, and print orientation (`dfam-fdm` `S1`–`S2`):

1. Identify whether each interface carries continuous preload or sustained
   stress (`sustained-clamp`), repeated cycling (`cyclic`), shock (`impact`), or
   brief/light load (`static`).
2. Confirm the material's creep / compression-set behavior is viable at
   `service_temp_c`, and confirm metal load-transfer hardware (washers, crush
   sleeves, heat-set inserts per [`dfam-fdm` `H1`](../../dfam-fdm/references/rules.md))
   where bolts clamp polymer under continuous torque.
3. Confirm primary bending/tension stress lies in XY — especially for PA-GF,
   whose Z/XY ratio (`0.30–0.55`) is lower than unfilled PA.

- **Falsifier:** Any of:
  - `load_type == sustained-clamp` (or constant-preload latch, bolted clamp, or
    motor mount) assigned to **PLA** at any temperature (`MAT2`);
  - elastomeric **TPU (85A–95A)** assigned to rigid torque retention or bolted
    clamp preload (compression set);
  - **PETG**, conditioned **PA**, or **TPU ~72D** assigned to high continuous
    preload near its thermal ceiling without documented derate or metal
    load-transfer hardware;
  - primary bending/peel load routed across Z layer lines (especially on
    **PA-GF**) without redesign or recorded deviation (`MAT3`).
- **Positive controls:**
  - A PLA hose/cable clamp or spring-latch enclosure held under constant preload
    at 22 °C **must fail**.
  - A Shore 85A TPU collar expected to retain rigid M3 bolt clamping torque
    **must fail** (compression set / compliance).
  - A PA-GF cantilevered motor-mount arm printed upright so bending peels Z
    layers **must be flagged** for anisotropic Z-peel risk.

## MC3 — Environment, UV, chemical, and moisture compatibility gate (rules `MAT4`, `MAT6`)

Check every active environmental exposure **and** every printer-viability gate
against [`materials.md`](materials.md) (and the spool TDS when a specific
agent, blend, or continuous immersion is involved):

1. `uv_outdoor`: verify outdoor/sunlight stability (not just initial color).
2. `chemical_exposure`: check each named agent (solvents, fuels, oils, cleaners,
   acids/bases, hot water/humidity) against the polymer chemistry (including
   ester vs. ether hydrolysis on TPU and swelling on PA6 vs. PA12).
3. Moisture & handling: confirm pre-print drying schedule, dry-box printing for
   hygroscopic grades (PA, PA-GF, TPU), and whether post-print moisture
   equilibration changes mating dimensions.
4. Printer gates: confirm `nozzle_hardness` (`hardened` for PA-GF),
   `enclosure_available` (with fume venting/filtration for ABS/ASA/PA), and bed
   adhesion/release prep (PA adhesive; PETG/TPU release layer on smooth PEI/glass).

- **Falsifier:** Any mismatch on an active gate:
  - `uv_outdoor == true` paired with unstabilized PLA, ABS, or unstabilized PA
    (with no documented UV coating/stabilizer);
  - incompatible `chemical_exposure` (e.g. acetone/ketones with ABS/ASA/PETG,
    fuel/aromatic solvent contact with ABS/ASA, strong acids/phenols with
    PA/PA-GF, hot-water immersion with ester TPU or PLA);
  - PA, PA-GF, or TPU specified without drying/dry-box handling, or PA tight
    fits leaving post-print moisture swell unaddressed;
  - PA-GF paired with `nozzle_hardness == brass`;
  - ABS, ASA, or PA paired with `enclosure_available == false` (or lacking
    fume handling for ABS/ASA/high-temp PA).
- **Positive controls:**
  - ABS with `uv_outdoor = true` **must fail** (prefer ASA).
  - ABS or PETG with `chemical_exposure = acetone` **must fail**.
  - PA-GF with `nozzle_hardness = brass` **must fail**.
  - ASA with `enclosure_available = false` **must fail**.
  - PA6 specified with no drying plan or unaddressed wet-equilibrium swell on a
    bearing/shaft fit **must be flagged**.

## MC4 — `ToleranceProfile` filament alignment check (rule `MAT7`)

Verify fit clearances trace cleanly to the right `ToleranceProfile` key for the
selected process and filament:

1. Resolve the active or requested profile key against
   [`vibe_cading/print_profiles.json`](../../../../vibe_cading/print_profiles.json)
   merged with the resolved `local/print_profiles_user.json` (shipped keys:
   `fdm_standard`, `pla`, `petg`, `tpu_95a`, `tpu_72d`, `abs_asa`,
   `resin_precise`, `cnc`).
2. Confirm the profile key **exists** in the merged registry (no typo or unknown
   filament name relying on fallback to `fdm_standard` with a warning).
3. Confirm **process and filament match** (and record the calibration caveat
   whenever using an uncalibrated shipped starting point rather than a
   machine-calibrated `<machine>__<material>[__<brand>]` key):
   - `resin_precise` and `cnc` are **not** valid for FDM prints;
   - shipped FDM material-class starting points map as: PLA → `pla` /
     `fdm_standard`, PETG → `petg`, ABS/ASA → `abs_asa` (small/medium bores;
     large-span shrinkage in slicer XY scaling), TPU 85A–95A → `tpu_95a`,
     TPU ~72D → `tpu_72d`;
   - **PA and PA-GF** have **no** shipped key — require a calibrated user key
     (`<machine>__<material>[__<brand>]` via
     [`vibe_cading/tools/calibrate.py`](../../../../vibe_cading/tools/calibrate.py))
     or explicit user confirmation before printable export.
4. Confirm zero hardcoded clearance literals appear in geometry or design specs;
   every mating allowance references a `ToleranceProfile` grade (`free`, `slip`,
   `press` — see [`docs/print-tolerances.md`](../../../../docs/print-tolerances.md)).
5. For any fresh user key in `local/print_profiles_user.json` used on narrow-slot
   features (e.g. Lego Technic cross-axles), confirm `slip.slot` is restated
   explicitly (surface-not-seed contract,
   [`docs/print-tolerances.md`](../../../../docs/print-tolerances.md) §5).

- **Falsifier:** Any of:
  - an unknown or typo'd profile key relying on fallback to `fdm_standard`;
  - a process mismatch (`resin_precise` or `cnc` assigned to an FDM filament);
  - a filament mismatch (e.g. `petg` or `tpu_95a` assigned to PLA, `tpu_95a`
    assigned to semi-rigid TPU ~72D, or `fdm_standard` silently used for
    ABS / ASA / TPU 85A–95A / TPU ~72D / PA / PA-GF with no calibration or
    explicit user confirmation);
  - a hardcoded clearance literal in geometry/design text with no
    `ToleranceProfile` grade source;
  - a fresh user key overriding only `slip.radial` while assuming `slip.slot` or
    `axial` is inherited from a shipped profile.
- **Positive controls:**
  - A TPU ~72D part assigned typo'd unknown key `"tpu72d"` (missing underscore —
    would fall back to `fdm_standard`) or unconfirmed `"fdm_standard"` **must fail**.
  - A PA-GF bracket assigned `"pa_gf"` (no shipped key) or unconfirmed
    `"fdm_standard"` **must fail**.
  - An FDM ABS bracket assigned `"resin_precise"` or `"cnc"` **must fail**.
  - A fresh `local/print_profiles_user.json` entry setting only `slip.radial` for a
    Technic cross-axle part **must flag** that missing `slip.slot` defaults to
    `0.0` (not inherited from shipped profiles).
  - A design spec proposing a bare literal clearance with no `ToleranceProfile`
    grade (`free` / `slip` / `press`) **must fail**.

## Reporting

For each check (`MC1`–`MC4`), report:

1. Inputs and data source used (typical table range vs. named spool TDS,
   `ΔT_margin`, active `ToleranceProfile` key and whether `shipped` or
   `user-calibrated`).
2. Positive-control result confirming the check catches its known-failing case.
3. Result on the candidate material / profile.
4. Disposition of each finding (material changed / DfAM delta passed to
   `dfam-fdm` / calibration requested / accepted deviation with reason).
