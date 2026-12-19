---
name: mesh-remix
description: Tool-agnostic decision gate, licensing/provenance workflow, and verification procedure for reusing or remixing external geometry (STL, 3MF, STEP) in a parametric CAD repository. Use before reverse-engineering a third-party mesh, wrapping an external asset with datums/joints, performing boolean cuts/grafts/splits/trims on imported meshes or solids, or preparing a remixed part for redistribution or printing.
---

# Mesh Remix

A tool-agnostic procedure for deciding *whether* and *how* to reuse or remix
external geometry (STL, 3MF, STEP) while preserving licensing compliance,
offline determinism, geometric integrity, and calibrated fits. The rules and
checks here name no specific host or provider.

> **Current repo scope:** `vibe-cading` currently ships pure-OCP B-rep STEP
> import/export (`import_step`, `export_step`, `export_stl` in
> [`vibe_cading/geometry/io.py`](../../../vibe_cading/geometry/io.py)) and
> B-rep `Solid` / `CutterProtocol` / `ToleranceProfile` primitives. It does
> **not** currently install or ship a mesh CSG or triangle-repair library. Any
> mesh-remix SDK wrapper, local asset resolver, or op name (`split_and_stretch`,
> `cut`, `graft`, `trim`) referenced below is a **tool-neutral concept or
> future optional backend feature**, not an existing importable API.

## When to use

- Before reverse-engineering a third-party STL, 3MF, or STEP into parametric
  code (apply the 4-tier gate first to avoid needless multi-thousand-line
  rebuilds).
- When wrapping an external asset as a reference envelope or base solid with
  named datums and joints.
- When modifying an external mesh or solid via cuts, grafts, trims, or
  split-and-stretch operations to mate with parametric features.
- Before committing, redistributing, or exporting a remixed asset.

Not for: **quick one-off STL edits** (a single throwaway trim, resize, or repair
for a one-time print). Those belong in a slicer or interactive mesh GUI tool,
not in a maintained repository class or module.

## Inputs

Record every input explicitly in the remix manifest or design artifact before
running geometry operations. Halt if any licensing or integrity field is missing
or unresolved.

| Field | Meaning | Allowed values / format |
|---|---|---|
| `source_format` | File format of the external input | `STL`, `3MF`, or `STEP` |
| `upstream_license` | License governing the upstream asset | SPDX identifier or explicit license terms (never blank) |
| `redistribution_mode` | How the upstream asset bytes are supplied | `platform_blob` (redistributed with attribution/manifest where permitted) or `byo_file` (user supplies upstream file locally; repo ships recipe only) |
| `allows_derivatives` | Whether upstream license permits derivative works | `true`, `false`, or `unknown` (`false` and `unknown` block remixing) |
| `sha256` | Integrity digest of the exact upstream file | Full 64-char lowercase hex SHA-256 string |
| `modification_kind` | Intended operation class | `pure_parametric`, `reference_envelope`, `wrap_with_datums`, `split_and_stretch`, `cut`, `graft`, `trim`, or combination |
| `target_profile` | Active tolerance profile for any mated cuts | Resolved `ToleranceProfile` / profile name (never hardcoded clearances) |
| `print_frame` | Mapping from raw source frame to print frame | Explicit unit scale factor (to mm), rotation/axis map, translation putting bed face at `Z = 0` (`+Z` build direction), and provenance note |

Fit clearances do **not** come from ad-hoc literals in this table — they come
from the project's tolerance model (in vibe-cading:
[`docs/print-tolerances.md`](../../../docs/print-tolerances.md), resolved via
`ToleranceProfile` and applied through `CutterProtocol`).

## Procedure

Work the steps in order. Steps 1–4 select the lowest adequate tier; steps 5–10
execute and verify any tier that consumes an external asset. Rule IDs refer to
[`references/rules.md`](references/rules.md), which states each rule, its
rationale, and its anti-patterns.

### Part A — Ordered 4-tier external-geometry decision gate (MR1)

Stop at the **lowest tier** that satisfies the functional requirement. Escalate
only with recorded justification.

1. **Tier 1 — Pure parametric generator.** Use for standards-driven geometry
   (fasteners, nuts, bearings, gears, grid brackets, hole patterns, simple
   analytical enclosures). Derive from nominal specs and centralized constants;
   do not wrap or remix a mesh. *(If analyzing a reference STEP/STL to verify
   dimensions, see
   [`vibe/references/step-and-validation.md`](../../references/step-and-validation.md).)*
2. **Tier 2 — Interface-only envelope.** Use when an external purchased or
   vendor part is mated *to* (not printed or modified) and only its mounting
   pattern, datum faces, and keep-out volume matter. Model the clean analytical
   interface envelope and keep-out region rather than recreating internal or
   cosmetic geometry.
3. **Tier 3 — Wrapped external asset with named datums/joints.** Use when an
   organic, sculpted, scanned, or injection-molded shell is reused *intact* as a
   base body or mating partner. Pin the verified file (`sha256` + license),
   normalize it to `print_frame`, and expose named datums and joint interfaces
   without reverse-engineering thousands of triangles into B-rep code.
4. **Tier 4 — Hybrid remix.** Use when external organic or shell geometry must
   be modified or extended with parametric features (calibrated fastener bores,
   mounts, bosses, length extensions, split joints). Combine the verified asset
   with composable non-destructive remix ops and parametric cutters.

### Part B — Remix execution & verification (Tiers 3–4)

5. **License, redistribution, and integrity gate (MR2).** Confirm
   `allows_derivatives` is `true`; block hidden-source publication for copyleft
   or ShareAlike derivatives; choose `platform_blob` vs. `byo_file`; verify the
   local input matches its pinned `sha256`.
6. **Offline asset resolution and engine selection (MR7, MR8).** Resolve all
   inputs from a local offline asset map (no build-time network fetches). Route
   high-triangle `STL`/`3MF` geometry to a mesh CSG kernel and analytical
   `STEP` solids to a B-rep kernel; do not feed dense meshes into B-rep
   booleans.
7. **Print-frame datum normalization (MR3).** Confirm millimeter units
   explicitly (never infer STL units silently), align the bed face to `Z = 0`
   with `+Z` build direction, and record exact transform provenance.
8. **Pre-boolean audit and repair (MR4).** Audit watertightness, 2-manifoldness,
   consistent outward winding, degenerate faces, and self-intersections before
   any boolean operation. Record any repair performed and its before/after delta;
   reject inputs that cannot be repaired cleanly.
9. **Composable remix operations and calibrated cuts (MR5, MR6).** Keep the
   pinned source immutable and compose non-destructive ops (`split_and_stretch`,
   `cut`, `graft`, `trim`) instead of manual triangle editing. Generate every
   mated cut via `ToleranceProfile` + `CutterProtocol` (zero raw offset
   literals).
10. **Verify before export or commit (MRC1–MRC5).** Run the checks in
    [`references/verification.md`](references/verification.md), positive control
    first, each with an explicit falsifier. For any FDM-printable output, also
    run the [`dfam-fdm`](../dfam-fdm/SKILL.md) procedure and verification pass.

## Related skills & references

| Topic | Reference |
|---|---|
| Remix rules (`MR1`–`MR8`) | [`references/rules.md`](references/rules.md) |
| Verification checks (`MRC1`–`MRC5`) | [`references/verification.md`](references/verification.md) |
| Printability review for FDM outputs | [`../dfam-fdm/SKILL.md`](../dfam-fdm/SKILL.md) |
| Existing STEP/STL inspection & surface diff tools | [`../../references/step-and-validation.md`](../../references/step-and-validation.md) |
| Fit grades & tolerance profile model | [`../../../docs/print-tolerances.md`](../../../docs/print-tolerances.md) |

## Output

When this skill is applied, report:

- **Tier decision:** selected tier (1–4) and brief rationale for rejecting lower
  tiers (or confirming a one-off edit belongs in a slicer/GUI instead).
- **Provenance record:** `source_format`, `upstream_license`,
  `allows_derivatives`, `redistribution_mode`, pinned `sha256`, attribution
  notice, and local asset map entry (no remote fetch URLs executed at build
  time).
- **Frame & engine record:** `print_frame` transform provenance (unit factor,
  rotation, translation), geometry engine used per input, and ordered remix op
  sequence (`split_and_stretch` / `cut` / `graft` / `trim`), noting any repairs
  applied.
- **Tolerance record:** `target_profile` and each `CutterProtocol` producer
  used for mated cuts (zero hardcoded clearance literals).
- **Verification summary:** per-check results for `MRC1`–`MRC5`, including
  parameters, positive-control outcomes, falsifiers checked, and disposition of
  every finding (fixed by rule `MRx` or accepted deviation with reason).
