# AGENTS.md — universal agent entry point

This is the single, host-neutral entry point for **any** AI coding agent working
in this repository. Whatever harness you run, start here.

## Universal Safety Invariants

- **Never Leak Secrets:** Never copy-paste, echo, or embed literal secret values (like API keys, tokens, or passwords) into command-line invocations, tool arguments, or conversational text. Always source secrets dynamically and reference them by name (double-quoted). Prefer auto-export sourcing — `set -a && . ./.env && set +a && gh ...` — so the tool reads the value straight from the environment (`gh` reads `$GH_TOKEN`); never interpolate the literal value into a command, and avoid fragile extraction idioms like `export $(grep … | xargs)`.

## Read this first

**All project, workflow, and convention instructions live in one canonical,
tool-neutral file:**

> ### → [`vibe/INSTRUCTIONS.md`](vibe/INSTRUCTIONS.md)

Read it in full before doing any work. It is the source of truth for agent
behaviour, workspace hygiene, validation invariants, the functional 2-seat
workflow, CAD conventions, and pointers to on-demand references. Nothing in
this file overrides it.

## Repository layout for agents

| Path | What it is |
|---|---|
| [`vibe/INSTRUCTIONS.md`](vibe/INSTRUCTIONS.md) | **Canonical** tool-neutral core instruction set — read this at cold start. |
| [`vibe/references/`](vibe/references/) | On-demand detailed references (CAD pitfalls, STEP/visual contracts, viewer/demos, git/PR policy) — read when triggered by the task. |
| [`vibe/agents/reviewer.md`](vibe/agents/reviewer.md) | Sole shipped subagent persona (`strong` tier) — fresh-context adversarial verifier for PRs, large architectural briefs, and instruction-graph edits. |
| [`vibe/commands/`](vibe/commands/) | Reusable command recipes (preview, view-3d, section, step-analyze, diff, build, init-workspace). |
| [`vibe/skills/`](vibe/skills/) | Modeling-tool-agnostic design skills (`dfam-fdm`, `structural-integrity`, `material-selection`, `parametric-design-ux`, `mesh-remix`). Each has a `SKILL.md` entry and optional tool-specific adapters under `references/stacks/`. |
| [`vibe/templates/`](vibe/templates/) | Design-brief and optional requirements templates. |
| [`docs/agentic-workflow.md`](docs/agentic-workflow.md) | Full workflow specification (Main Agent + Independent Reviewer + ad-hoc Scouts/Workers). |

## How to onboard your agent

1. Load [`vibe/INSTRUCTIONS.md`](vibe/INSTRUCTIONS.md) into the agent's context.
   All files under `vibe/` are read directly — no per-clone runtime scaffolder
   or host-specific wrapper is required.
2. Load only the [`vibe/references/`](vibe/references/) modules and
   [`vibe/skills/`](vibe/skills/) triggered by the current task (indexed at the
   top of `vibe/INSTRUCTIONS.md`).
3. When spawning an independent review subagent, spawn it in a fresh context
   with [`vibe/agents/reviewer.md`](vibe/agents/reviewer.md) and only the
   artifact/diff paths under review.

## Capability tiers

This repo uses three abstract capability tiers (`strong`, `mid`, `cheap`) per
[`vibe/INSTRUCTIONS.md`](vibe/INSTRUCTIONS.md) §5. Map them to your host's
concrete models:

| Tier | Typical seat |
|---|---|
| `strong` | Main session (design, architecture, implementation, governance), [`reviewer`](vibe/agents/reviewer.md) (fresh-context adversarial review), integrity-critical work |
| `mid` | Ad-hoc worker seats: STEP/reference digests, mechanical multi-file fan-out, scoped parallel implementation |
| `cheap` | Ad-hoc scout seats: read-only codebase search, log/artifact scans |
