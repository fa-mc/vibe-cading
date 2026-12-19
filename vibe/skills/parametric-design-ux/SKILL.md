---
name: parametric-design-ux
description: Tool-agnostic UX and contract design for turning mechanical CAD generators into layman-proof, shareable parametric Designs. Use when exposing parameters to end users, defining presets, designing validation and bounds, configuring shareable URLs, preparing a generator for public catalog/schema export, or auditing a parametric part's usability and robustness across its legal slider domain.
---

# Parametric Design UX

A tool-agnostic procedure for turning a mechanical CAD generator into a
layman-proof, shareable parametric Design — safe across every legal knob
combination, self-documenting in plain English, and stable under URL sharing.
The rules and checks here name no modeling tool or UI framework; any CAD stack
behind a shared solid/schema contract applies them directly.

## When to use

- Before designing the public constructor or configurator interface of a new
  parametric Design.
- When refactoring an engineering-oriented generator into a shareable part for
  non-specialists, makers, or public catalogs.
- When reviewing a generator's parameter list, presets, validation errors,
  print-frame defaults, or schema compatibility before release.

Not for: purely internal geometry helpers that never surface to end users, or
physical printability checks alone — pair with
[`dfam-fdm`](../dfam-fdm/SKILL.md) for FDM overhang, wall, bridge, and fit
rules.

## Inputs

Every decision below is scoped by these inputs. Use the defaults unless the
target product or audience says otherwise; ask only when the audience tier or
preset set is genuinely ambiguous.

| Input | Meaning | Default |
|---|---|---|
| `target_audience` | Primary consumer tier (`layman` / `maker` / `engineer`) controlling knob count, label jargon, and advanced-tier visibility | `layman` |
| `exposed_knobs_budget` | Allowed count of primary user-facing knobs (secondary tuning goes to collapsible tiers; internal constants stay private) | `3–7` (`layman`); documented per tier for `maker` / `engineer` |
| `backend` | Modeling tool or kernel contract implementing the generator (CadQuery, `build123d`, or any stack emitting a closed solid) | backend-neutral (`Solid` / [`protocols.py`](../../../vibe_cading/protocols.py)) |
| `coupled_constraints` | Mathematical relations coupling parameters to each other and to physical/DfAM minimums across the legal domain | derived per part from geometry and process defaults |
| `presets` | Curated, real-world named parameter sets giving a guaranteed-valid starting point | at least 2 realistic configurations (or 1 baseline + domain variants) |
| `profile_policy` | How printer/process fit clearances are resolved and hidden from non-specialists | delegated to `ToleranceProfile` via `resolve_profile()`; `profile` lives outside the `layman` tier |

Fit clearances do **not** come from raw user-facing floats in this table — they
come strictly from the project's tolerance model (in vibe-cading:
[`docs/print-tolerances.md`](../../../docs/print-tolerances.md), fit grades
`free` / `slip` / `press`).

## Procedure

Work the steps in order; each step constrains the next. Rule IDs refer to
[`references/rules.md`](references/rules.md), which gives each rule's
statement, rationale, and fix patterns.

1. **Audience framing (UX1, UX4).** Declare `target_audience` and what physical
   outcome the user controls. Write the top-level docstring declaring what
   `(0, 0, 0)` represents and who the primary tier serves.
2. **Parameter tiering (UX1, UX6, UX8).** Partition every input into primary
   (`layman`, within `exposed_knobs_budget`), advanced (`maker` / `engineer`,
   including `profile`), or derived/internal. Fold correlated choices into
   presets rather than exposing redundant knobs.
3. **Intuitive units, signs, and naming (UX2, UX4, UX8).** Choose positive
   signs where larger means more of the named thing, plain-English labels,
   explicit units (`mm` / `deg` / `count`), and `Literal[...]` enums with glosses.
   Preserve shipped parameter names for shareable URL stability.
4. **Coupled geometric invariants (UX3, UX7).** Define explicit `min`, `max`,
   `step`, and enum domains plus every coupled constraint (wall clearances,
   ligament margins, fillet limits, array fit, DfAM minimums) so no legal
   combination self-intersects, collapses walls, or breaks printability.
5. **Fail-fast validation (UX5).** Enforce type, finiteness, bound, enum, and
   coupled-constraint checks before running geometry operations. Raise
   `ValueError` with actionable messages; never silently clamp invalid input.
6. **Safe presets and tolerance delegation (UX4, UX6).** Author curated
   real-world `presets` covering common use cases. Route all fit clearances
   through `ToleranceProfile` fit grades — never raw clearance floats for
   `layman` users or hardcoded literals in geometry.
7. **Print-frame default and single-solid contract (UX7).** Anchor default
   output flat in the print frame (`+Z` up, bed face at `Z = 0`) and satisfy
   the backend-neutral solid/cutter/joint protocol with closed, watertight
   single-solid topology (or an explicitly declared kit count).
8. **Corner-sweep and contract verification (UC1–UC4).** Run the checks in
   [`references/verification.md`](references/verification.md). Every check
   states its falsifier and starts with a positive control — a check that
   cannot fail is not a check.

## Output

When applying this skill to create, refactor, or review a shareable parametric
Design, report:

- **Context:** `target_audience`, `backend`, `exposed_knobs_budget`, active
  `profile_policy`, and declared `(0, 0, 0)` origin / default print-frame face.
- **Parameter tier table:** each parameter's tier (`primary` / `advanced` /
  `internal`), type, unit, `min` / `max` / `step` or `enum` (`Literal[...]`)
  with plain-English label and gloss, sign direction, and URL-stability status
  (`unchanged` / `added` / `deprecated`).
- **Coupled invariants & presets:** every coupled constraint expression and the
  list of curated `presets` with their real-world intent.
- **Per-step audit & dispositions:** rule IDs checked (`UX1`–`UX8`), violations
  found (with parameter or line location), and fix chosen or accepted deviation
  (with rationale and worst-case cost).
- **Verification results (`UC1`–`UC4`):** positive-control result, corner-sweep
  sampling plan, negative-test results, schema/`engine_api` output, and final
  pass/fail disposition.
