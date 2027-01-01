---
name: dfam-fdm
description: Design-for-Additive-Manufacturing review for FDM (filament) 3D-printed parts, independent of the modeling tool (CadQuery, build123d, Blender, or any other). Use when designing, modifying, or reviewing any part that will be FDM-printed — choosing print orientation, avoiding supports, sizing walls/holes/text, setting fits and clearances, placing hardware (heat-set inserts, captive nuts, snap-fits), or checking a model for printability before export.
---

# DfAM — FDM

A tool-agnostic procedure for making a part printable on a filament (FDM) printer
*by design*, rather than by slicer settings. The rules and checks here name no
modeling tool; tool-specific idioms live in [`references/stacks/`](references/stacks/).

## When to use

- Before modeling a new printed part (the decisions below cascade — orientation first).
- When reviewing or modifying an existing printed part.
- Before exporting a part for printing (run the verification pass).

Not for: resin (SLA/MSLA), SLS, or machined parts — their constraints differ.

## Inputs (process parameters)

Every rule is a function of these, not a fixed number. Use the defaults unless the
user's printer or material says otherwise; ask only when a fussy fit depends on it.

| Symbol | Meaning | Default |
|---|---|---|
| `n` | nozzle diameter | 0.4 mm |
| `e` | extrusion (line) width | 0.45 mm |
| `h` | layer height | 0.2 mm |
| `θ_max` | max self-supporting overhang, measured from vertical | 45° |
| `L_bridge` | max unsupported bridge span | 10 mm |
| material | PLA / PETG / ABS-ASA / TPU | PLA |

Fit clearances do **not** come from this table — they come from the project's
tolerance model (in vibe-cading: [`docs/print-tolerances.md`](../../../docs/print-tolerances.md),
fit grades `free` / `slip` / `press`).

## Procedure

Work the steps in order; each one constrains the next. The rule IDs refer to
[`references/rules.md`](references/rules.md), which gives each rule's statement,
rationale, and fix patterns.

1. **Orientation (O1–O3).** Pick the build direction and the bed face before
   anything else. Decide it from: load paths (layers are the weak direction),
   which faces must be accurate (XY is more accurate than Z; vertical holes are
   rounder than horizontal), which faces need a good finish, and which choice
   needs no supports. Record the choice in the design artifact.
2. **Overhangs and bridges (OH1–OH5, P1).** Every downward-facing surface is
   either on the bed, within `θ_max` of vertical, a bridge ≤ `L_bridge` anchored at
   both ends, or redesigned (chamfer, teardrop, sacrificial layer, split).
   Check counterbores and steps that open toward the bed (OH5). Any support
   still needed is handled per P1 and recorded as a deviation.
3. **Minimum features (M1–M4).** Walls, pins, slots, holes, and text sized in
   multiples of `e` (XY) and `h` (Z).
4. **First layer (B1–B3).** Elephant's-foot relief on mating bottom edges; enough
   bed contact; no fillets on bed edges.
5. **Fits and assembly (F1–F4).** Clearances and fastener bores from standard
   tables + the tolerance model; print-in-place gaps; user-calibrated
   `press`-grade sizing from primary-source/standard OD or a multi-bore fit-test
   coupon for uncalibrated metal-to-plastic press fits; split parts that cannot
   be printed support-free.
6. **Strength (S1–S3).** Load along layers; snap-fits and cantilevers lying in
   the XY plane; no sharp re-entrant corners on stressed features.
7. **Hardware (H1–H3).** Heat-set inserts, captive nuts, screws into plastic.
8. **Verify (before export).** Run the checks in
   [`references/verification.md`](references/verification.md). Each check states
   its falsifier and starts with a positive control — a check that cannot fail
   is not a check.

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

When this skill is used for a review, report per step: the rule IDs checked, the
violations found (with location), and the fix chosen. For a new design, record the
orientation decision and any accepted deviations (with the reason) in the design
artifact.
