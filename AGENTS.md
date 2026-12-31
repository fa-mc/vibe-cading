# AGENTS.md — universal agent entry point

This is the single, host-neutral entry point for **any** AI coding agent working
in this repository. Whatever harness you run, start here.

## Universal Safety Invariants

- **Never Leak Secrets:** Never copy-paste, echo, or embed literal secret values (like API keys, tokens, or passwords) into command-line invocations, tool arguments, or conversational text. Always source secrets dynamically and reference them by name (double-quoted). Prefer auto-export sourcing — `set -a && . ./.env && set +a && gh ...` — so the tool reads the value straight from the environment (`gh` reads `$GH_TOKEN`); never interpolate the literal value into a command, and avoid fragile extraction idioms like `export $(grep … | xargs)`.

## Read this first

- **Working on this repository:** load [`vibe/INSTRUCTIONS.md`](vibe/INSTRUCTIONS.md) in full — canonical repo invariants, git/worktree rules, verification standards, and CAD conventions.
- **Designing a 3D part for an end user:** load [`vibe/workflows/design-part.md`](vibe/workflows/design-part.md) + [`vibe/skills/`](vibe/skills/) — ambiguity-gated intent & 2D layout confirmation followed by autonomous build *(also load [`vibe/INSTRUCTIONS.md`](vibe/INSTRUCTIONS.md) when working inside this repo checkout)*.

## Repository layout for agents

| Path | What it is |
|---|---|
| [`vibe/INSTRUCTIONS.md`](vibe/INSTRUCTIONS.md) | **Canonical** tool-neutral repo instruction set — read this at cold start when developing `vibe-cading`. |
| [`vibe/workflows/design-part.md`](vibe/workflows/design-part.md) | Standalone end-user part-design workflow (ambiguity check + 2D SVG confirmation when open-ended → autonomous build). |
| [`vibe/skills/`](vibe/skills/) | Modeling-tool-agnostic design skills (`dfam-fdm`, `structural-integrity`, `material-selection`, `parametric-design-ux`, `mesh-remix`) with optional stack adapters under `references/stacks/`. |
| [`vibe/references/`](vibe/references/) | On-demand detailed references (CAD pitfalls, STEP/drawing analysis, on-demand previews/demos, git/PR policy). |
| [`vibe/lenses/`](vibe/lenses/) | Composable fresh-context review lenses (`strong` tier) — shared protocol plus focused lenses for pre-PR verification of non-trivial diffs and instruction-graph edits. |
| [`vibe/commands/`](vibe/commands/) | Reusable command recipes (`export`, `preview`, `view-3d`, `section`, `step-analyze`, `diff`, `init-workspace`). |
| [`docs/agentic-workflow.md`](docs/agentic-workflow.md) | Concise overview of the end-user and repo workflows. |

## Capability tiers

This repo uses three abstract capability tiers (`strong`, `mid`, `cheap`) per
[`vibe/INSTRUCTIONS.md`](vibe/INSTRUCTIONS.md) §4. Map them to your host's
concrete models:

| Tier | Typical work |
|---|---|
| `strong` | Main session (design, architecture, implementation), pre-PR fresh-context lens review ([`vibe/lenses/`](vibe/lenses/)), integrity-critical work |
| `mid` | Ad-hoc delegation: STEP/reference digests, mechanical multi-file edits, parallel implementation slices |
| `cheap` | Ad-hoc scans: read-only codebase search, log/artifact scans |
