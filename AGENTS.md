# AGENTS.md — universal agent entry point

This is the single, host-neutral entry point for **any** AI coding agent working
in this repository. Whatever harness you run, start here.

## Universal Safety Invariants

- **Never Leak Secrets:** Never copy-paste, echo, or embed literal secret values (like API keys, tokens, or passwords) into command-line invocations, tool arguments, or conversational text. This creates a severe security breach by exposing credentials in command histories, agent transcripts, and logs. Always source secrets dynamically and reference them by name (double-quoted). Prefer auto-export sourcing — `set -a && . ./.env && set +a && gh ...` — so the tool reads the value straight from the environment (`gh` reads `$GH_TOKEN`); never interpolate the literal value into a command. Avoid fragile extraction idioms like `export $(grep … | xargs)`, which word-split and corrupt values containing spaces, quotes, or shell metacharacters.

## Read this first

**All project, workflow, and convention instructions live in one canonical,
tool-neutral file:**

> ### → [`vibe/INSTRUCTIONS.md`](vibe/INSTRUCTIONS.md)

Read it in full before doing any work. It is the source of truth for agent
behaviour, workspace hygiene, validation gates, the multi-role workflow, CAD
conventions, and known modelling pitfalls. Nothing in this file overrides it.

## Repository layout for agents

| Path | What it is |
|---|---|
| [`vibe/INSTRUCTIONS.md`](vibe/INSTRUCTIONS.md) | **Canonical** tool-neutral instruction set — read this. |
| [`vibe/agents/`](vibe/agents/) | Role personas — `admin`, `designer`, `tl`, `developer`. Read the relevant `vibe/agents/<role>.md` before adopting that role. |
| [`vibe/commands/`](vibe/commands/) | Reusable command recipes (preview, section, step-analyze, diff, view, view-web, build, init-workspace). |
| [`vibe/skills/`](vibe/skills/) | Modeling-tool-agnostic design skills (e.g. `dfam-fdm` — design for FDM printing). Each has a `SKILL.md` entry and tool-specific adapters under `references/stacks/`. |
| [`vibe/templates/`](vibe/templates/) | Requirement / design-brief templates. |
| [`docs/agentic-workflow.md`](docs/agentic-workflow.md) | Full multi-role workflow specification. |

## How to onboard your agent

1. Load [`vibe/INSTRUCTIONS.md`](vibe/INSTRUCTIONS.md) into the agent's context.
   All files under `vibe/` are read directly — no per-clone runtime scaffolder
   or host-specific wrapper is required.
2. When acting as a named role, first read that role's persona file under
   [`vibe/agents/`](vibe/agents/) — do not infer it from memory.
3. Activate roles however your host supports it (subagents, slash commands, or an
   `@role` mention). The roles and rules are identical across hosts; only the
   *invocation mechanism* differs.

## Role tiers

Each persona under [`vibe/agents/`](vibe/agents/) declares an abstract capability
`tier` in its frontmatter (`strong` for `admin` and `tl`; `mid` for `designer`
and `developer`), and non-role spawns use `strong` / `mid` / `cheap` per
`vibe/INSTRUCTIONS.md` §5 (*Orchestrator-Brain Routing*). Map these abstract
tiers to your host's own concrete models:

| Tier | Typical seat |
|---|---|
| `strong` | `admin`, `tl`, adversarial / fresh-context review, design judgment, integrity-critical verdicts |
| `mid` | `designer`, `developer`, research digests, drafting, implementation against an approved brief |
| `cheap` | read-only file search and log/artifact scan seats |
