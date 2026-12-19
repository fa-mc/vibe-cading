# Agentic Workflow

This repository uses a **functional 2-seat + ad-hoc workers** workflow rather than rigid human-org-chart personas. The human contributor owns backlog prioritization (PM), project policy, licensing, releases, public `build.toml` preset registrations, destructive git actions, and human design gates; routine PR merges after independent fresh-context review and green CI follow [vibe/references/git-and-pr-policy.md](../vibe/references/git-and-pr-policy.md).

## Seats

| Seat | Definition | Tier | Responsibility |
|---|---|---|---|
| **Main Agent** | [vibe/INSTRUCTIONS.md](../vibe/INSTRUCTIONS.md) | `strong` | Drives the end-to-end loop with the user — requirements, CAD/domain design, code architecture, implementation, shaded PNG / 3D HTML visual checks, session wrap-ups, and instruction maintenance — governed by phase gates rather than persona walls. |
| **Independent Reviewer** | [vibe/agents/reviewer.md](../vibe/agents/reviewer.md) | `strong` | Sole shipped subagent persona. Runs in a **fresh context** with only the artifact/diff paths under review to verify claims empirically against live source, check OSS architecture & CAD/DfAM invariants, and issue `APPROVE`, `APPROVE WITH COMMENTS`, or `BLOCK`. |
| **Ad-Hoc Scouts & Workers** | Untemplated task brief | `cheap` / `mid` *(escalatable to `strong`)* | Optional context-isolation or parallel fan-out seats: `cheap` for read-only search/scans; `mid` for verbose STEP/STL reference digests, mechanical multi-file edits, or scoped parallel implementation; `strong` for integrity-critical work or work-seat escalation from `mid`. |

## Task Tracks & Phase Gates

Choose the lightest track that preserves the required gate:

```text
1. TRIVIAL / CLEAR FIX
   Implement & validate ──► PR ──► Independent Reviewer (1×) ──► Autonomous Merge

2. EVERYDAY NON-TRIVIAL PART / FEATURE
   Align on requirements/dims in chat + [Explicit Go-Ahead] (brief & visual-contract SVG optional)
     ──► Implement, run DfAM-FDM, inspect shaded PNG sheet (render_png.py --sheet) & tests
     ──► PR ──► Independent Reviewer (1×) ──► Autonomous Merge

3. LARGE ARCHITECTURAL / SHARED-CONTRACT / MULTI-PART ASSEMBLY / MULTI-PR CHANGE
   [Optional Requirements] ──► Design Brief (docs/design_plans/)
     ──► Independent Reviewer (1× pre-code check) ──► [Human Design Gate]
     ──► Implement & validate ──► PR ──► Independent Reviewer (1×) ──► Autonomous Merge

4. INSTRUCTION-GRAPH CHANGES (AGENTS.md, vibe/, docs/agentic-workflow.md)
   Draft diff (no brief needed)
     ──► Independent Reviewer (1× before commit, if new rule / new file / reshape)
     ──► PR ──► [Human Sign-Off if policy/autonomy/review-gate/licensing] ──► Merge
```

### Why these gates (and not more)

- **Lightweight Track 2:** Everyday single-part CAD work is aligned in chat and verified with headless shaded PNG contact sheets (`render_png.py --sheet`), optional zero-server interactive HTML/GLB previews (`render_3d.py`), `dfam_check.py`, `section_slicer.py`, unit tests, and fresh-context PR review — no boilerplate brief or byte-pinned SVG needed per part.
- **Design Brief + Pre-code Independent Review (Track 3 only):** Reserved for cross-cutting architecture, shared protocols/APIs, multi-part assemblies, or multi-PR plans where bad contracts are costly to unwind — using **one** thorough `reviewer` instead of multiplying persona reviews.
- **Post-implementation Independent Review (every PR):** An author is structurally blind to their own framing. One unprimed fresh-context `reviewer` inspecting the actual diff and live repo provides genuine independence without org-chart handoff overhead.

## Fresh-Context Isolation (Mandatory for Reviews)

Every `reviewer` spawn MUST obey two isolation invariants:
1. **Cold persona adoption:** the subagent loads [vibe/agents/reviewer.md](../vibe/agents/reviewer.md) directly — the main session never prepends working hypotheses or framing notes.
2. **Minimal inputs:** pass only the paths/diff/PR under review — never dialog logs, working notes, "what to look for" hints, or prior review findings. On `BLOCK`, fix the findings and spawn a **new** fresh reviewer rather than re-using the prior conversation.

## Design Brief Format (Track 3)

Track 3 design briefs live in `docs/design_plans/` (tracked in git) following [vibe/templates/_template_design.md](../vibe/templates/_template_design.md) (for large or ambiguous Track 3 initiatives, optionally lock requirements first via [vibe/templates/_template_requirements.md](../vibe/templates/_template_requirements.md)):

1. **Objective** — concise scope statement.
2. **Architecture / Approach** — chosen approach, rejected alternatives, coordinate system (grounded in a visual source for CAD parts), and optional `iso_ne` visual contract SVG from `visual_contracts/` (registered in [visual_contracts.toml](../visual_contracts.toml) if committed).
3. **Dimension Table** — key dimensions with their sources (STEP analysis, drawing, Lego spec, user input).
4. **Special Considerations** — tolerances, DfAM-FDM decisions ([vibe/skills/dfam-fdm/SKILL.md](../vibe/skills/dfam-fdm/SKILL.md)), assembly order, interference risks.
5. **Data & Interface Contracts** — public APIs, protocols, or CLI contracts (when applicable).
6. **Implementation Plan, Tests & Success Criteria** — atomic tasks, concrete assertions with explicit **falsifiers** (including pre-merge representative-scale checks), and objective completion criteria.
7. **Sign-Off** — Pre-code Reviewer, Human Design Gate, and PR Review status.

## On-Demand Reference Modules

To keep cold-start context lean across sessions and subagents, detailed procedures live under `vibe/references/` and are loaded only when triggered (indexed in [vibe/INSTRUCTIONS.md](../vibe/INSTRUCTIONS.md)):

- [vibe/references/cad-pitfalls.md](../vibe/references/cad-pitfalls.md) — OCCT (`CadQuery` / `build123d`) pitfalls, multi-part assemblies, sweeps, tolerance constants.
- [vibe/references/step-and-validation.md](../vibe/references/step-and-validation.md) — previews, optional visual contracts, Step 0 drawing orientation, STEP/STL RE tools & conformance.
- [vibe/references/viewer-and-demos.md](../vibe/references/viewer-and-demos.md) — shaded PNG sheet standing rule, zero-server 3D HTML/GLB previews (`render_3d.py`), `demo()`, `assemble()`.
- [vibe/references/git-and-pr-policy.md](../vibe/references/git-and-pr-policy.md) — force-push, branch-deletion, remote-write verification, autonomous PR merge, wrap-up hygiene sweep.
