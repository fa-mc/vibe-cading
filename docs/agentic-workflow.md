# Agentic Workflow

This project uses a structured workflow for complex tasks. Four **Contributor Roles** are shipped as agent personas under `vibe/agents/`; backlog prioritisation (PM) is left to the human contributor, who holds final authority for project policy, destructive actions, and explicit human-gated decisions (while PR merges after independent fresh-context review and green CI follow [vibe/INSTRUCTIONS.md](../vibe/INSTRUCTIONS.md) §5).

## Roles

| Role | Type | Responsibility |
|---|---|---|
| **Admin** | Contributor | Workflow governance and the instruction set (`AGENTS.md`, `vibe/INSTRUCTIONS.md`, role files, and docs). Clarifies requirements, runs mid-session interventions, initiates the design flow, and orchestrates wrap-ups. Diagnoses and routes; does not write model code, design briefs, or architectural blueprints. Surfaces policy-level changes to the human for sign-off. |
| **Designer** | Contributor | Domain reasoning and brainstorming. Pre-digests reference material, resolves design ambiguity, chooses dimensions and constraints. Produces a design brief — *what* to build and *why*. Reviews Developer output against acceptance criteria. |
| **TL** | Contributor | Code/system architecture: shared abstractions, component boundaries, base-class and `Protocol`/`ABC` contracts, cross-cutting refactors, `vibe_cading/tools/` CLI design, and post-implementation architectural review. **Invoked for architecturally-significant work only** — a new shared abstraction, a `cq_utils.py` / base-class change, a refactor spanning multiple model families. Everyday single-part creation flows Designer → Developer without it. |
| **Developer** | Contributor | Per-part code structure (classes, methods, build pipeline). Implements the design brief, runs analysis tools, validates output. Escalates design blockers to the Designer and architecturally-significant decisions to the TL. |

## Phases

```
┌─────────────────────────────────────────────────────────────────┐
│  1. REQUIREMENTS          User ←→ Admin                          │
│     Clarify scope, constraints, and acceptance criteria.         │
│     Admin ensures instructions cover the task domain, then       │
│     routes: trivial → Developer; non-trivial → Designer.         │
├─────────────────────────────────────────────────────────────────┤
│  2. DESIGN                User ←→ Designer                        │
│     Designer produces a design brief (docs/design_plans/).       │
│     All domain ambiguities are resolved here, not deferred.      │
│     User approves the brief before proceeding.                   │
├ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ┤
│  2b. ARCHITECTURE (only if architecturally significant)          │
│     Admin pulls in the TL. TL designs shared abstractions,       │
│     contracts, and boundaries in an architecture plan before     │
│     the Developer writes code. Skipped for everyday parts.       │
├─────────────────────────────────────────────────────────────────┤
│  3. EXECUTION             Developer (autonomous)                 │
│     Developer owns per-part code structure, then implements.     │
│     On design blockers → Designer (3a); on architectural         │
│     blockers → TL (3a). On completion → Review (phase 4).        │
├ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ┤
│  3a. ESCALATION   Developer → Designer (design) / TL (arch)      │
│     Developer pauses, documents the blocker in the brief/plan.   │
│     The resolving role updates it; the Developer resumes.        │
├─────────────────────────────────────────────────────────────────┤
│  4. REVIEW                Designer + TL validate output          │
│     Designer checks deliverables against acceptance criteria.    │
│     TL reviews code architecture against structural invariants   │
│     (architecturally-significant work only).                     │
│     If criteria not met → back to phase 3 with corrections.      │
└─────────────────────────────────────────────────────────────────┘
```

**Exception:** instruction-graph changes skip the phase 1–2 *artifacts* but not independent review — see *Instruction-Graph Changes* in [vibe/INSTRUCTIONS.md](../vibe/INSTRUCTIONS.md) §5.

## Invoking Roles

Each contributor role's canonical persona is tracked under `vibe/agents/` (tool-neutral). Every AI agent host loads the canonical persona file directly (via its subagent mechanism, a slash command, or an `@role` mention) — no host-specific runtime wrapper or scaffolder is required. Each persona declares an abstract capability `tier` (`strong` or `mid`) in its frontmatter, which your host maps to its own concrete models. The four roles below are shipped; **PM** (backlog prioritisation) is intentionally not shipped — the human contributor drives it. The human retains final authority over project policy and human-gated approvals; routine PR merges follow *PR Merge After Independent Review & Green CI* in [vibe/INSTRUCTIONS.md](../vibe/INSTRUCTIONS.md) §5.

| Role | Canonical persona | Tier | When to invoke |
|---|---|---|---|
| Admin | `vibe/agents/admin.md` | `strong` | Workflow governance, instruction maintenance, mid-session interventions, design-flow orchestration, and session wrap-ups |
| Designer | `vibe/agents/designer.md` | `mid` | Domain reasoning, reference material analysis, design briefs, and acceptance review |
| TL | `vibe/agents/tl.md` | `strong` | Architecturally-significant shared abstractions, `Protocol`/`ABC` contracts, cross-cutting refactors, and post-implementation architectural review |
| Developer | `vibe/agents/developer.md` | `mid` | Per-part code structure, implementation against an approved brief, and validation execution |

## Design Brief Format

Design briefs are stored in `docs/design_plans/` (tracked in git).  See
[vibe/templates/_template_design.md](../vibe/templates/_template_design.md)
for the required format.

A design brief must follow the sections in `vibe/templates/_template_design.md`:

1. **Objective** — concise scope statement derived from requirements.
2. **Architecture / Approach** — chosen approach, design decisions, and alternatives rejected, plus:
   - **Coordinate system** — axis mapping, origin, orientation decisions (resolved by the Designer, not deferred to the Developer).
   - **Visual contract (CAD tasks)** — embedded `iso_ne` preview SVG from `visual_contracts/` (registered in `visual_contracts.toml`).
3. **Dimension Table** — every key dimension with its source (STEP analysis, reference drawing, Lego spec, user input).
4. **Special Considerations** — tolerances, print orientation / DfAM decisions, assembly order, interference risks, material constraints.
5. **Implementation Plan & Success Criteria** — numbered tasks/deliverables and measurable acceptance criteria.
6. **Tests** — concrete test cases and validation commands to run after completion.
7. **Escalations** — appended by the Developer during execution if blockers arise.

**What the brief does NOT contain:** Code structure, class names, method
signatures, or build pipeline — per-part structure is the Developer's
responsibility; architecturally-significant structure (shared abstractions,
base-class and `Protocol`/`ABC` contracts) is decided by the TL in a separate
architecture plan, not deferred to the Developer ad hoc.

## Escalation Protocol

When the Developer encounters a blocker during execution:

1. **Stop work** on the blocked deliverable.
2. **Document the blocker** by appending to the design brief (or the TL's
   architecture plan) under `## Escalations`:
   - What was attempted
   - What failed or is ambiguous
   - What decision is needed
3. **Continue** with unblocked deliverables if possible.
4. **Route by blocker type:**
   - **Design blocker** (a dimension, feature intent, or geometry question) →
     invoke the **Designer** (the `designer` subagent).
   - **Architectural blocker** (a shared contract that won't generalise, an
     abstraction forcing boundary hacks) → invoke the **TL** (the `tl` subagent).
5. The resolving role updates the brief/plan and the Developer resumes.

