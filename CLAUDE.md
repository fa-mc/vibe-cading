@vibe/INSTRUCTIONS.md

## Universal Safety Invariants

- **Never Leak Secrets:** Never copy-paste, echo, or embed literal secret values (like API keys, tokens, or passwords) into command-line invocations, tool arguments, or conversational text. This creates a severe security breach by exposing credentials in command histories, agent transcripts, and logs. Always source secrets dynamically and reference them by name (double-quoted). Prefer auto-export sourcing — `set -a && . ./.env && set +a && gh ...` — so the tool reads the value straight from the environment (`gh` reads `$GH_TOKEN`); never interpolate the literal value into a command. Avoid fragile extraction idioms like `export $(grep … | xargs)`, which word-split and corrupt values containing spaces, quotes, or shell metacharacters.

# Claude Code Specifics

The canonical, tool-neutral instruction set for this project is imported above
from [vibe/INSTRUCTIONS.md](vibe/INSTRUCTIONS.md). This file holds only the
instructions that depend on Claude Code's specific mechanisms (subagent
invocation, slash-command paths, runtime alias scaffolding). Agents on any other host enter
through the universal [AGENTS.md](AGENTS.md) at the repo root, which routes to
the same canonical `vibe/INSTRUCTIONS.md`. A host that prefers a native file
(`.github/copilot-instructions.md`, `.cursor/rules/`, etc.) can add one that
likewise imports the canonical instructions; none ship yet.

## Subagent Invocation

The Admin, Designer, TL, and Developer roles defined in
[vibe/agents/](vibe/agents/) are surfaced through Claude Code's subagent
mechanism:

- Delegate workflow governance, instruction maintenance, mid-session
  interventions, and design-flow orchestration via the `admin` subagent —
  `Agent` tool with `subagent_type: "admin"`, or via user prompt *"use the
  admin agent to ..."* (or an `@admin` mention).
- Delegate domain/design work via the `designer` subagent —
  `subagent_type: "designer"`.
- Delegate code/system architecture — shared abstractions, base-class and
  `Protocol`/`ABC` contracts, cross-cutting refactors, post-implementation
  architectural review — via the `tl` subagent — `subagent_type: "tl"`.
  Invoke the TL only for architecturally-significant work; everyday
  single-part creation flows Designer → Developer without it.
- Delegate implementation/execution via the `developer` subagent —
  `subagent_type: "developer"`.
- *Note:* `pm` (Project Manager — backlog curation, cross-task
  prioritisation) is intentionally *not* shipped as a tracked subagent or
  slash command. On an open-source clone the human contributor drives
  backlog prioritisation directly; maintainers who prefer a dedicated PM
  agent can load their own persona from `~/.claude/` per-host. The `admin`,
  `designer`, `tl`, and `developer` subagents are the complete contributor
  toolkit; no additional install is required.

### Tier → model mapping (Claude Code)

*Orchestrator-Brain Routing* in [vibe/INSTRUCTIONS.md](vibe/INSTRUCTIONS.md) §5
requires an explicit tier on every non-role spawn. For Claude Code the tiers map
to the `model` parameter of the `Agent` tool:

| Tier | `model` | Typical seat |
|---|---|---|
| strong | `opus` | adversarial / fresh-context review, design judgment, integrity-critical verdicts |
| mid | `sonnet` | research digests, drafting, implementation against an approved brief |
| cheap | `haiku` | read-only file search and log/artifact scan seats |

Spawning one of the four shipped roles (`subagent_type: "admin" | "designer" |
"tl" | "developer"`) **passes no `model`** — the pin in the canonical
`vibe/agents/<role>.md` frontmatter governs (`admin`/`tl`: `opus`;
`designer`/`developer`: `sonnet`), and `vibe_cading/tools/init-claude-runtime.sh`
propagates it into the per-clone `.claude/agents/`. Escalate a role seat by
spawning a separate non-role seat with an explicit `model`, never by overriding
the pinned tier at the call site.

## `.claude/` runtime aliases

Claude Code discovers subagents at `.claude/agents/<name>.md` and project
slash commands at `.claude/commands/<name>.md`, and model-invoked skills at
`.claude/skills/<name>/SKILL.md`. The canonical content for this project lives
at [vibe/agents/](vibe/agents/), [vibe/commands/](vibe/commands/) and
[vibe/skills/](vibe/skills/) (tracked); the entire `.claude/` tree is
per-clone scratch (git-ignored, except for `.claude/settings.json`).

To populate `.claude/agents/`, `.claude/commands/` and `.claude/skills/` with
runtime aliases that delegate to the canonical content under `vibe/`, run:

    vibe_cading/tools/init-claude-runtime.sh

This script is idempotent and safe to re-run. Run it after every fresh clone,
and again after editing any file under `vibe/agents/`, `vibe/commands/` or
`vibe/skills/` (a skill's frontmatter) so
the runtime aliases stay in sync.

## Workspace Initialization (Claude Code addendum)

Steps 1–2 of workspace initialization are described in
[vibe/INSTRUCTIONS.md](vibe/INSTRUCTIONS.md) (universal). For a Claude Code
session specifically, also run step 3:

3. Seed the per-clone `.claude/` runtime aliases by running
   `vibe_cading/tools/init-claude-runtime.sh` (see *`.claude/` runtime aliases* above).
