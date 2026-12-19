# Mesh Remix verification

Tool-neutral checks to run on every Tier 3–4 external-geometry wrap or remix
before export, commit, or redistribution. Rule IDs refer to
[`rules.md`](rules.md); inputs and output contract are defined in
[`../SKILL.md`](../SKILL.md).

Every check below follows two mandatory rules (matching
[`dfam-fdm` verification](../../dfam-fdm/references/verification.md)):

- **State the falsifier.** Each check defines the concrete achievable outcome
  that proves the remix fails. A check that cannot fail is not evidence.
- **Positive control first.** Before trusting any "clean / nothing found / pass"
  report, run the check against a known-defective fixture and confirm it flags
  the defect. A broken probe and a clean remix look identical otherwise. The
  controls listed below are the minimum.

> **Tooling note:** `vibe-cading` does not currently ship a mesh-CSG or
> triangle-repair library. Implement or execute these checks in whichever mesh
> or B-rep verification backend is active; keep any future mesh-verification
> helper isolated as an optional backend tool.

All geometric checks run in the normalized **`print_frame`** (`+Z` build
direction, bed face at `Z = 0`, millimeter units).

## MRC1 — Input/output watertight, manifold, and consistent-winding gate (rules MR4, MR8)

Inspect **both** the input (before and after any logged repair) and the final
remixed output:

- Open/boundary edge count (edges incident to 1 face).
- Non-manifold edge count (edges incident to 3 or more faces) and pinched
  non-manifold vertices.
- Winding consistency and signed volume (every closed shell oriented outward,
  positive signed volume).
- Degenerate (zero-area) triangle count.
- On B-rep solids (`STEP` path), also confirm valid closed shell topology.

- **Falsifier:** any boundary/open edge (> 0), any non-manifold edge (> 0),
  negative signed volume / inverted shell, zero-area triangle (> 0), or unclosed
  shell on the final output — or passing an unrepaired input failing any of
  these into a boolean operation.
- **Positive controls:**
  - A closed unit cube with one face deleted reports open/boundary edges > 0.
  - A closed unit cube with all triangle windings reversed reports negative
    signed volume.
  - Two cubes sharing a single edge (bowtie edge) report non-manifold edge
    count > 0.

## MRC2 — Volume-delta and bounding-box sanity gate (rules MR3, MR5, MR7)

Compare input and output signed volumes (`V_in`, `V_out`) and axis-aligned
bounding boxes (`bbox_in`, `bbox_out`) against the analytical expectation of
`modification_kind`:

- `wrap_with_datums`: `V_out ≈ V_in` and rotated/translated `bbox_out` matches
  `bbox_in` (no unintended scaling or lost volume).
- `split_and_stretch` by `ΔL` along axis `a`: `bbox_out` grows by `ΔL` along
  axis `a` while perpendicular axes stay unchanged within tessellation
  tolerance, and `V_out - V_in ≈ A_cross · ΔL`.
- `cut` with cutter volume `V_cut`: `V_out < V_in`, removed volume lies in
  `(0, V_cut]` and matches the expected intersection volume; `bbox_out` does
  not grow unexpectedly.
- `graft` with added volume `V_add`: `V_out > V_in`, added volume lies in
  `(0, V_add]` (accounting for intentional interior overlap).
- `trim`: `V_out < V_in`, trimmed plane sits at the declared coordinate, and
  `bbox_out` shrinks along the cut axis.
- **Unit & determinism check:** confirm `bbox_out` spans match known physical
  dimensions in mm (no inch/meter scaling error). Re-run the local offline
  pipeline twice and confirm matching `V_out` and `bbox_out` (or identical
  canonical hash when export bytes are deterministic).

- **Falsifier:** volume-delta sign or magnitude contradicts the declared edit
  (including a zero-delta no-op on a `cut`/`graft`/`trim`/`split_and_stretch`),
  unexpected expansion or distortion on untouched bbox axes, implausible
  non-mm scale, or divergent results between identical offline runs.
- **Positive controls:**
  - A `cut` whose cutter is placed outside the target bounding box yields
    `ΔV = 0` and fails as a no-op edit.
  - A calibration cube scaled by `25.4` (simulating an unchecked inch-authored
    STL) fails the mm physical-span sanity check.

## MRC3 — Non-self-intersection and connected-component-count gate (rules MR4, MR5)

Check the output for triangle-triangle self-intersections (excluding faces
sharing a legitimate vertex or edge) and count topological connected components
against the declared body count `N` (`N = 1` for a monolithic part, or `N > 1`
only for an explicitly multi-body split remix).

- **Falsifier:** self-intersection count > 0, or connected-component count ≠ `N`
  (revealing either a failed boolean union leaving separate overlapping shells,
  or stray detached slivers/islands created by a `cut` or `trim`).
- **Positive controls:**
  - Two overlapping cubes concatenated without boolean resolution report
    self-intersections > 0 and component count `2` when `N = 1` is declared.
  - A valid main body plus a deliberate detached `1 mm³` fragment reports
    component count `2` when `N = 1` is declared.

## MRC4 — License, attribution, and `sha256` provenance gate (rules MR2, MR7)

Validate the remix manifest and local resolved asset map deterministically:

1. `upstream_license` is non-empty and `allows_derivatives` is explicitly
   `true`.
2. `redistribution_mode` is explicitly `platform_blob` or `byo_file`:
   - `platform_blob`: upstream license permits redistribution and derivatives,
     and attribution + license notice are present beside the asset.
   - `byo_file`: zero upstream source bytes are tracked in the repository (only
     the recipe, manifest, and attribution reference).
3. If `upstream_license` includes copyleft or ShareAlike terms, confirm source
   / remix recipe disclosure and license compatibility — no hidden-source
   binary-only publication.
4. Recomputed SHA-256 of every local upstream input matches its pinned `sha256`
   digest byte-for-byte.
5. Every asset resolves from the local asset map with zero network fetch URLs
   executed during build or test.

- **Falsifier:** missing or ambiguous license terms, `allows_derivatives` is
  `false` or `unknown`, hidden-source publication of a copyleft/ShareAlike
  derivative, `byo_file` asset bytes tracked in version control, any `sha256`
  mismatch, or any runtime network fetch attempt.
- **Positive controls:**
  - Flipping a single byte in a temporary copy of the input file fails the
    `sha256` match check.
  - A manifest fixture declaring `allows_derivatives: false` (and a separate
    ShareAlike fixture omitting source/recipe disclosure) is rejected.
  - An asset-map fixture pointing to an `https://` URL fails the offline
    resolution check.

## MRC5 — Print-frame `Z = 0` and overhang sanity on modified regions (rules MR3, MR6)

1. **Print-frame alignment:** verify `|min(Z)| ≤ ε` (small numeric tolerance)
   with `+Z` build direction and mm units, and confirm logged `print_frame`
   transform provenance reproduces the exported orientation.
2. **Modified-region overhang check:** run the
   [`dfam-fdm` C1/C2/C5](../../dfam-fdm/references/verification.md) overhang,
   bridge, and floating-island checks, partitioning faces into **modified /
   newly added regions** (cut walls, grafted bosses/flanges, stretch bridges,
   split faces) vs. unmodified upstream surfaces. Report both separately so
   existing cosmetic overhangs do not mask a newly introduced unprintable ledge.
3. **Calibrated-cut provenance:** confirm every mated cut traces to a
   `ToleranceProfile` + `CutterProtocol` source (consistent with
   [`dfam-fdm` C6](../../dfam-fdm/references/verification.md)), with zero raw
   clearance literals.

- **Falsifier:** `|min(Z)| > ε` (part floating above or sunk below the bed),
  missing `print_frame` transform provenance, any modified/added downward face
  with `n̂.z < −sin(θ_max)` outside classified legal bridges or recorded accepted
  deviations, any floating island introduced by the remix, or any mated cut
  lacking a `ToleranceProfile` source.
- **Positive controls:**
  - Translating a valid output by `ΔZ = +0.5 mm` (or `-0.5 mm`) fails the
    `Z = 0` bed-plane check.
  - Grafting an unsupported horizontal `15 mm` cantilever ledge onto a vertical
    side wall triggers the modified-region overhang check, while adding a `45°`
    chamfered gusset underneath (at `θ_max = 45°`) clears it.

## Reporting

For each check (`MRC1`–`MRC5`), report:

- **Inputs & parameters:** `source_format`, `upstream_license`,
  `redistribution_mode`, `allows_derivatives`, `sha256`, `modification_kind`,
  `target_profile`, engine used, `θ_max` / `ε` tolerances, and declared body
  count `N`.
- **Positive-control results:** pass/fail confirming each probe detected its
  seeded defect before interpreting the remix result.
- **Remix check results:** measured values on input (pre/post-repair) and
  output, highlighting modified-region findings separately from upstream
  baseline.
- **Disposition:** every finding marked either fixed (citing rule `MR1`–`MR8`)
  or accepted deviation (with written reason).
