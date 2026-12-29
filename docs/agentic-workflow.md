# Agentic Workflow

`vibe-cading` separates **end-user part design** from **repository development** so non-professional users get a fast, low-friction design loop while repo changes stay clean and verified without unnecessary ceremony.

## Two Workflows

| Context | Entry Point | Flow |
|---|---|---|
| **Designing a 3D part for a user** | [vibe/workflows/design-part.md](../vibe/workflows/design-part.md) | Gauge task ambiguity (jump straight to 3D when tightly specified; confirm plain-language intent + quick 2D SVG layout before 3D on open-ended/non-obvious designs) → autonomous design & build using [`vibe/skills/`](../vibe/skills/) → deliver with active-profile note. No mid-build engineering checkpoints. |
| **Developing `vibe-cading` (repo PRs)** | [vibe/INSTRUCTIONS.md](../vibe/INSTRUCTIONS.md) | Work in `.worktrees/<slug>` → implement & run local tests/lint → 1 fresh-context pre-PR review on non-trivial diffs → open PR → green CI → autonomous squash-merge. |

## Seats & Pre-PR Review

- **Main Agent (`strong`):** Runs end-to-end — intake, CAD/code design, implementation, and programmatic verification — with no persona walls or mandatory design briefs.
- **Ad-Hoc Subagents (`cheap` / `mid` / `strong`):** Optional helpers for noisy repo scans (`cheap`), mechanical multi-file edits or STEP digests (`mid`), or isolated heavy work (`strong`). Always name the tier explicitly.
- **Independent Reviewer ([vibe/agents/reviewer.md](../vibe/agents/reviewer.md), `strong`):** Sole shipped subagent persona. Run **before opening the PR** against local `git diff main` (no separate post-PR review pass):
  - **Skip** on trivial/small self-contained fixes where CI + self-check suffice.
  - **Run 1× pre-PR** on non-trivial code, shared API/contract changes, complex CAD mechanisms, or instruction-graph edits.
  - **Fresh-context isolation:** Load `reviewer.md` cold with *only* the diff/file paths under review (never author hypotheses or prior findings). On `BLOCK`, fix locally and spawn a new fresh reviewer.

## Human Authority

Human sign-off is reserved for high-impact or irreversible actions: project policy (autonomy, review gates, licensing), releases, public `build.toml` preset registrations, and destructive git actions (force-pushing active PRs, deleting unmerged branches). Routine PRs with green CI merge autonomously per [vibe/references/git-and-pr-policy.md](../vibe/references/git-and-pr-policy.md).

## Modular References & Skills

- **Engineering skills ([vibe/skills/](../vibe/skills/)):** `dfam-fdm`, `structural-integrity`, `material-selection`, `parametric-design-ux`, `mesh-remix`.
- **On-demand references ([vibe/references/](../vibe/references/)):** [cad-pitfalls.md](../vibe/references/cad-pitfalls.md), [step-and-validation.md](../vibe/references/step-and-validation.md), [viewer-and-demos.md](../vibe/references/viewer-and-demos.md), [git-and-pr-policy.md](../vibe/references/git-and-pr-policy.md).
