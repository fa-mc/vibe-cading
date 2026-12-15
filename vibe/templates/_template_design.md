# Design: [Task Name]
<!-- Filename: YYYY-MM-DD-<task-slug>_design.md  (tracked in git under docs/design_plans/) -->

## Meta
- **Date**: <!-- YYYY-MM-DD (must match filename prefix) -->
- **Requirements ref**: <!-- optional path to YYYY-MM-DD-<task-slug>_req.md, or brief summary of user request -->
- **Track**: <!-- Everyday Part / Feature | Large Architectural / Multi-PR -->
- **Pre-code independent review**: <!-- Required (architectural/shared-contract) | N/A (everyday part / feature) -->

---

## Objective
<!-- One sentence restatement of goal and constraints. -->

## Architecture / Approach

### Approach chosen
<!-- Describe the solution: design decisions, geometry/module architecture, data flow, and key parameters. -->

### Coordinate system
<!-- For CAD tasks: origin (0, 0, 0), axis directions, print frame, and visual source grounding the orientation (or explicit statement if symmetric/conventional). -->

### Visual contract (CAD tasks)
<!-- REQUIRED for new CAD model classes and tasks changing visible geometry.
     See vibe/references/step-and-validation.md. Embed the co-located iso_ne preview SVG immediately below.
     Optional for refactors / internal API changes / non-CAD tasks. -->

![Design preview — iso_ne](../../visual_contracts/<YYYY-MM-DD>-<task-slug>_design_iso_ne.svg)

<!-- Optional additional views for asymmetric or hole-pattern-bearing geometry:
     ![top](../../visual_contracts/<slug>_design_top.svg)  ![front](../../visual_contracts/<slug>_design_front.svg) -->

### Alternatives rejected
<!-- - Option X: rejected because ... -->

## Dimension Table
<!-- For CAD tasks: every key dimension with its source (STEP analysis, reference drawing, Lego spec, user input). -->

| Dimension | Value | Source |
|---|---|---|
| | | |

## Special Considerations
<!-- Tolerances, print orientation / DfAM-FDM decisions (vibe/skills/dfam-fdm/SKILL.md), assembly order, interference risks, material constraints. -->
-

## Data & Interface Contracts
<!-- Specify public classes, protocols, schemas, method signatures, invariants, and error semantics when applicable. -->
-

## Implementation Plan
<!-- Sequenced, atomic, independently verifiable tasks. -->
- [ ] **T1** –
- [ ] **T2** –
- [ ] **T3** –

## Tests
<!-- Concrete test cases with explicit assertions AND falsifiers (what broken code would fail the test).
     PRE-MERGE REPRESENTATIVE-SCALE ROW (required for new model classes, build.toml changes, or build/pipeline tools):
     include at least one row exercising the real full-scale path (e.g. `python3 build.py`, full `boolean_diff.py`, or full CI test suite)
     prior to merge. See vibe/INSTRUCTIONS.md §4. -->

| # | Test description | Expected assertion & falsifier | File / location |
|---|---|---|---|
| 1 | | | |
| 2 | | | |

## Success Criteria
<!-- Measurable, objectively verifiable conditions for completion. -->
1.
2.

## Out of Scope
-

## Known Risks & Mitigations

| Risk | Mitigation |
|---|---|
| | |

---

## Decisions & Notes
<!-- Key design trade-offs, open questions resolved with the user, or mid-implementation escalations. -->

---

## Sign-Off

### Pre-Implementation Gates
- [ ] **Pre-code Independent Reviewer** *(required for large architectural / shared-contract / multi-PR briefs; mark N/A for everyday part / feature)* — verdict appended below
- [ ] **Human Design Gate** *(required before coding non-trivial tasks; visual contract `_iso_ne.svg` embedded and reviewed for CAD tasks)*

### Implementation & Verification
- [ ] All Implementation Plan tasks completed (`[x]`)
- [ ] Visual contract SVG regenerated from implemented class & registered in `visual_contracts.toml` *(if CAD task)*
- [ ] Validation & tests passed — summary: <!-- e.g. "N/N tests pass, dfam_check 7/7, build.py 19/19" -->
- [ ] Live viewer push & screenshot proof confirmed *(if model/geometry changed)*

### Post-Implementation / PR Review
- [ ] **Independent Reviewer** (fresh-context PR diff review via `vibe/agents/reviewer.md`) — verdict: <!-- APPROVE | APPROVE WITH COMMENTS -->
- [ ] **Merged** — <!-- Autonomous squash-merge per vibe/references/git-and-pr-policy.md, or Human Approved if policy/release gated -->

---

## Independent Review Log
<!-- Appended by pre-code fresh-context reviewer subagent(s) with verdict, findings, and verified checks (post-implementation PR reviews are posted on the PR, not appended here). -->
