# Review Lenses — Fresh-Context Pre-PR Verification

Composable, provider-neutral verification lenses for pre-PR review ([docs/agentic-workflow.md](../../docs/agentic-workflow.md)). Instead of role personas, pre-PR review runs in a **fresh context** (`strong` capability tier) using only the lenses triggered by the diff, catching bugs, wrong assumptions, and contract breaks that CI and the author cannot see.

## When to Run

- **Skip** on trivial, self-contained fixes where CI + self-check suffice (typos, link fixes, minor formatting, small self-contained bug fixes).
- **Default — 1 fresh-context pass composing applicable lenses:** on non-trivial code, public API/contract changes, complex CAD mechanisms, or instruction-graph edits, load this protocol plus every triggered lens below against local `git diff main` *before* opening the PR (no separate post-PR review pass).
- **Large or multi-domain PRs — parallel per-lens fan-out:** when a diff is large or spans multiple high-risk domains (e.g., new CAD mechanisms *and* public API/contract changes, or cross-cutting instruction changes), prefer running each triggered lens in its own parallel fresh-context pass so heavy checks (like `structural_check.py`) are not crowded out and wall time stays bounded. Every pass issues its own verdict; any single `BLOCK` blocks the PR.

## Lens Index & Triggers

| Lens | When to Load |
|---|---|
| [correctness.md](correctness.md) | **Always** — every reviewed diff (logic, edge cases, backward compatibility, falsifiable tests, positive controls) |
| [contracts-and-architecture.md](contracts-and-architecture.md) | Touching shared library code, public APIs, protocols, tolerance profiles, exports/intent, CLI tools, MCP, `engine_api.json`, or `pyproject.toml` |
| [cad-and-mechanisms.md](cad-and-mechanisms.md) | Touching 3D CAD models, cutters, assemblies, or mechanical joints/mechanisms |
| [instruction-graph.md](instruction-graph.md) | Touching `AGENTS.md`, `vibe/`, or `docs/agentic-workflow.md` |

## Audit Discipline & Isolation Rules

Apply every loaded lens with skeptical, empirical rigor. Verify material claims directly against live files, `git status`, `git diff main`, and any new untracked files. Do not rubber-stamp, and do not repeat mechanical checks CI already enforces (`python3 -m flake8`, SPDX headers, `__main__`, `ocp_vscode`, backend isolation, doc-link syntax).

- **Primary sources only:** Start the review with only this file, the triggered lens file(s), and the local diff / file paths under review — never feed author hypotheses, prior conversation history, or earlier review findings into the review context. Inspect any live repo files, call sites, skills, and references directly as needed to verify claims.
- **Strictly read-only:** Never edit tracked files or rewrite the branch. Clean up any `tmp/` probe you run.
- **Fresh on retry:** If a pass returns `BLOCK`, the author fixes locally and launches a *new* fresh-context pass (never resume the blocked review context). Under per-lens fan-out, re-run every blocking lens plus any lens affected by the fix.

## Output Contract

Return a concise, scannable report:

1. **Verdict:** `APPROVE`, `APPROVE WITH COMMENTS`, or `BLOCK` — listing the lenses applied.
2. **Blocking Findings** (if any): numbered list with `[lens]`, `file:line`, defect, evidence, and concrete fix.
3. **Non-Blocking Notes** (if any): brief items worth considering.
4. **Verified Checks:** exact files inspected and commands/probes executed.
