---
name: structural-integrity
description: Tool-agnostic structural integrity review for load-bearing mechanical parts, independent of the modeling tool (CadQuery, build123d, Blender, or any other). Use when designing, modifying, or reviewing any part that carries external loads, bending, torsion, snap-fit deflection, or bolted/clamped joints — aligning load paths against FDM Z-anisotropy, sizing fillets, shells, bosses, and gussets, checking fastener edge distance and creep margins, relieving keyways and slots, and verifying minimum cross-sections, strain limits, and mechanical load transfer.
---

# Structural Integrity

A tool-agnostic procedure for designing a part to survive its expected mechanical
loads *by geometry and orientation*, rather than hoping infill or adhesive saves an
under-sectioned design. The rules and checks here name no modeling tool;
tool-specific idioms live in [`references/stacks/`](references/stacks/).

This skill complements [`dfam-fdm`](../dfam-fdm/SKILL.md): `dfam-fdm` governs
printability (overhangs, bridges, minimum printable features, bed adhesion), while
`structural-integrity` governs load paths, stress concentrations, strain limits,
joints, and structural margins.

## When to use

- Before modeling a load-bearing bracket, mount, housing, gear hub, lever, boss,
  flange, or snap-fit clip (load path and orientation cascade into every feature).
- When reviewing or modifying an existing part that carries static, cyclic, or
  assembly preload.
- Before exporting a structural part for printing or testing (run the verification
  pass in [`references/verification.md`](references/verification.md)).

Not for: purely cosmetic unstressed parts, or as a substitute for formal FEA,
physical destructive testing, or regulatory certification on safety-critical,
life-safety, or pressurized structures.

## Inputs (material & process parameters)

Every rule and check is a function of these parameters, not hidden magic numbers.
Defaults below are conservative starting points for unverified generic PLA on a
0.4 mm nozzle — **not** certified material properties. Replace them with supplier
datasheets or printed coupon measurements whenever loads matter, and state every
assumption in the design artifact.

| Symbol | Meaning | Default (starting estimate) |
|---|---|---|
| `sigma_xy` | in-plane (along-filament) tensile/yield design strength | 45 MPa (PLA) |
| `sigma_z` | inter-layer (Z-axis) tensile/bonding design strength | 15 MPa (PLA) |
| `E_xy` | in-plane flexural/elastic modulus | 2800 MPa (PLA) |
| `eps_allow` | allowable bending/operating strain (state whether cyclic-derated) | 0.015 (1.5%, PLA single-use; lower for repeated cycles) |
| `n` | nozzle diameter | 0.4 mm |
| `e` | extrusion (line) width | 0.45 mm |
| `h` | layer height | 0.2 mm |
| `wall_loops` | perimeter / wall loop count per side | 4 |
| load direction | primary tension, bending-fiber, shear, and torsion axes in print frame (`+Z` build) | declare per load case |
| material | PLA / PETG / ABS-ASA / PA / TPU (or non-FDM isotropic stock) | PLA |
| `safety_factor` | target design factor of safety (`SF`) | 2.0 (static); ≥ 3.0 (impact/cyclic/Z-loaded) |

Fit clearances do **not** come from this table — they come from the project's
tolerance model (in vibe-cading: [`docs/print-tolerances.md`](../../../docs/print-tolerances.md),
fit grades `free` / `slip` / `press`).

## Procedure

Work the steps in order; upstream decisions constrain downstream sizing. Rule IDs
refer to [`references/rules.md`](references/rules.md), which gives each rule's
statement, formulas, rationale, and fix patterns.

1. **Load path & orientation (`ST1`, `ST11`).** Trace every load from point of
   application to support in the print frame (`+Z` build). Orient primary tension
   and bending fibers in the XY layer plane where `sigma_xy` governs, not across
   Z layers (`sigma_z`). Eliminate thin unsupported flanges under bending.
2. **Shells, bosses & ribs (`ST6`, `ST7`).** Size structural skins via `wall_loops`
   and `e` (outer fibers dominate bending/torsion), not high infill percentages.
   Size boss walls around holes/inserts for hoop stress and tie tall bosses into
   walls with filleted ribs or triangular gussets.
3. **Stress concentrations (`ST2`, `ST9`).** Apply `r/t` root-fillet floors on
   cantilevers, ribs, bosses, and stepped junctions. Radius keyways, shaft slots,
   and lightening cutouts; keep high-stress notches out of peak bending zones.
4. **Compliant features & snap-fits (`ST3`).** Place flexing beams and living
   hinges in XY. Size deflection, length, thickness, and taper profile so peak
   bending strain stays within `eps_allow` with the declared `safety_factor`.
5. **Torsion & shear paths (`ST8`).** Route torque through closed hollow sections
   rather than open channels, and keep shear planes aligned with continuous webs
   and filament planes rather than pure inter-layer shear.
6. **Fasteners, preload & multi-part transfer (`ST4`, `ST5`, `ST10`).** Check edge
   distance, pitch, bearing, tear-out, and net-section tension on every hole
   (measured from toleranced bore bounds and teardrop apexes). Address polymer
   creep under clamp load with washers, inserts, captive nuts, or metal limiters.
   Transfer structural loads across parts with mechanical interlocks, not adhesive
   alone.
7. **Deviations & safety factors (`ST12`).** Record every accepted deviation,
   assumed material property, load case, and resulting margin in the design
   artifact rather than silently widening bounds or reducing `safety_factor`.
8. **Verify (before export).** Run checks `SC1`–`SC5` in
   [`references/verification.md`](references/verification.md). Every check states
   its falsifier and begins with a positive control — a check that cannot fail is
   not a check.

## Using a stack adapter

Read the adapter for the tool you are modeling in:

| Stack | Adapter |
|---|---|
| CadQuery | [`references/stacks/cadquery.md`](references/stacks/cadquery.md) |
| build123d | [`references/stacks/build123d.md`](references/stacks/build123d.md) |
| Blender, other | none yet — apply the rules and checks from their tool-neutral statements; if you work out a reusable idiom, propose a new adapter file |

An adapter maps rules and checks to that tool's idioms where the tool needs one;
anything it does not map is applied from its tool-neutral statement. It never adds
or changes a rule; if an adapter needs a rule the core lacks, the rule goes in
`rules.md`.

## Output

When this skill is used for a review, report per step:

- the inputs assumed (`sigma_xy`, `sigma_z`, `E_xy`, `eps_allow`, `n`, `e`, `h`,
  `wall_loops`, material, `safety_factor`, print-frame transform, and load case),
- the rule IDs (`ST1`–`ST12`) and verification checks (`SC1`–`SC5`) evaluated,
- each positive-control result alongside the part result,
- violations found (with exact feature location and governing metric), and
- the fix chosen or accepted structural deviation (`ST12`, with margin and reason).

For a new design, record the load path, print orientation, material assumptions,
resulting minimum `safety_factor`, and any accepted deviations in the design
artifact.
