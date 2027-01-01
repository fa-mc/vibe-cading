# Agentic Workflow

`vibe-cading` separates **end-user part design** from **repository development** so non-professional users get a fast, low-friction design loop while repo changes stay clean and verified without unnecessary ceremony.

## Two Workflows

| Context | Entry Point | Flow |
|---|---|---|
| **Designing a 3D part for a user** | [vibe/workflows/design-part.md](../vibe/workflows/design-part.md) | Gauge task ambiguity (jump straight to 3D when tightly specified; confirm plain-language intent + quick 2D SVG layout before 3D on open-ended/non-obvious designs) → autonomous design & build using [`vibe/skills/`](../vibe/skills/) → deliver with active-profile note. No mid-build engineering checkpoints. |
| **Developing `vibe-cading` (repo PRs)** | [vibe/INSTRUCTIONS.md](../vibe/INSTRUCTIONS.md) | Work in `.worktrees/<slug>` → implement & run local tests/lint → fresh-context pre-PR lens review on non-trivial diffs → open PR → green CI → autonomous squash-merge. |

## Execution & Lens-Based Pre-PR Review

- **Main session (`strong`):** Runs end-to-end — intake, CAD/code design, implementation, and programmatic verification — with no persona/role walls or mandatory design briefs.
- **Ad-hoc delegation (`cheap` / `mid` / `strong`):** Optional subagents for noisy repo scans (`cheap`), mechanical multi-file edits or STEP digests (`mid`), or isolated heavy work (`strong`). Always name the tier explicitly.
- **Pre-PR Review Lenses ([vibe/lenses/README.md](../vibe/lenses/README.md), `strong`):** Composable, provider-neutral verification lenses (`correctness`, `contracts-and-architecture`, `cad-and-mechanisms`, `instruction-graph`) replace role/persona reviewers. Run **before opening the PR** against local `git diff main` (no separate post-PR review pass):
  - **Skip** on trivial/small self-contained fixes where CI + self-check suffice.
  - **Default (1× fresh-context pass):** load `vibe/lenses/README.md` plus the triggered lens file(s) cold with *only* the diff/file paths under review (never author hypotheses or prior findings).
  - **High-risk / cross-cutting PRs (optional fan-out):** run separate parallel fresh-context passes per triggered lens; any single `BLOCK` blocks the PR.
  - **Fresh on retry:** on `BLOCK`, fix locally and run a fresh pass (never resume the blocked review context).

## Human Authority

Human sign-off is reserved for high-impact or irreversible actions: project policy (autonomy, review gates, licensing), releases, public `build.toml` preset registrations, and destructive git actions (force-pushing active PRs, deleting unmerged branches). Routine PRs with green CI merge autonomously per [vibe/references/git-and-pr-policy.md](../vibe/references/git-and-pr-policy.md).

## Modular Lenses, Skills & References

- **Review lenses ([vibe/lenses/](../vibe/lenses/)):** [README.md](../vibe/lenses/README.md) (protocol & triggers), [correctness.md](../vibe/lenses/correctness.md), [contracts-and-architecture.md](../vibe/lenses/contracts-and-architecture.md), [cad-and-mechanisms.md](../vibe/lenses/cad-and-mechanisms.md), [instruction-graph.md](../vibe/lenses/instruction-graph.md).
- **Engineering skills ([vibe/skills/](../vibe/skills/)):** `dfam-fdm`, `structural-integrity`, `material-selection`, `parametric-design-ux`, `mesh-remix`.
- **On-demand references ([vibe/references/](../vibe/references/)):** [cad-pitfalls.md](../vibe/references/cad-pitfalls.md), [step-and-validation.md](../vibe/references/step-and-validation.md), [viewer-and-demos.md](../vibe/references/viewer-and-demos.md), [git-and-pr-policy.md](../vibe/references/git-and-pr-policy.md).
