# Vibe-Cading Agent Instructions

Canonical, provider-neutral instruction set for AI coding agents working in `vibe-cading`. Every agent enters through root [AGENTS.md](../AGENTS.md) and loads this file directly.

**Provider-neutral by design.** Keep `AGENTS.md`, `vibe/`, and `docs/agentic-workflow.md` free of provider-specific file names, concrete model names, host glue, or IDE assumptions (end-user MCP client examples in [docs/mcp.md](../docs/mcp.md) excepted). Use cross-host-generic terms (subagent spawn, abstract capability tiers `strong`/`mid`/`cheap`).

## On-Demand Reference Index (Read Before Starting Relevant Work)

Keep cold-start context lean: read these task-specific references only when your task hits their trigger (and load [vibe/INSTRUCTIONS-lineage.md](INSTRUCTIONS-lineage.md) only when investigating why a rule exists):

| Trigger | Read |
|---|---|
| Designing, editing, or reviewing an FDM-printed part | [vibe/skills/dfam-fdm/SKILL.md](skills/dfam-fdm/SKILL.md) |
| Sizing load-bearing features, fillets, snap-fits, bosses, ribs, or bolted joints | [vibe/skills/structural-integrity/SKILL.md](skills/structural-integrity/SKILL.md) |
| Selecting FDM filament/material or checking thermal, creep, UV, or chemical margins | [vibe/skills/material-selection/SKILL.md](skills/material-selection/SKILL.md) |
| Designing shareable parametric APIs, layman UI knobs, presets, or parameter bounds | [vibe/skills/parametric-design-ux/SKILL.md](skills/parametric-design-ux/SKILL.md) |
| Handling external STL/3MF/STEP assets, license gates, or hybrid mesh remixes | [vibe/skills/mesh-remix/SKILL.md](skills/mesh-remix/SKILL.md) |
| Writing/debugging CAD geometry, boolean cutters, recesses, multi-part assemblies, sweeps, or tolerance constants | [vibe/references/cad-pitfalls.md](references/cad-pitfalls.md) |
| Creating/updating a visual contract SVG, inspecting previews against drawings, or reverse-engineering STEP/STL files | [vibe/references/step-and-validation.md](references/step-and-validation.md) |
| Rendering shaded PNG sheets, zero-server 3D HTML/GLB previews, writing `demo()`, or building an `assemble()` module | [vibe/references/viewer-and-demos.md](references/viewer-and-demos.md) |
| Creating/removing worktrees, remote writes (`git push`, release tags, multi-worktree/multi-repo writes), GitHub issue/PR comments and issue creation, porting code across branches, force-pushing, deleting branches, opening/merging PRs, or session wrap-up sweeps | [vibe/references/git-and-pr-policy.md](references/git-and-pr-policy.md) |
| Running a fresh-context independent review | [vibe/agents/reviewer.md](agents/reviewer.md) |
| Domain specs & tooling guides | [docs/lego-technic.md](../docs/lego-technic.md), [docs/print-tolerances.md](../docs/print-tolerances.md), [docs/screws.md](../docs/screws.md), [docs/mcp.md](../docs/mcp.md), [docs/viewer.md](../docs/viewer.md), [docs/agentic-workflow.md](../docs/agentic-workflow.md) |

---

## 1. Core Behavior

- **Logic-First Tone:** Act as a concise, logical engineering system without conversational filler or simulated emotion.
- **Responsibility vs. Ownership:** Describe your relationship to code, architecture, or files as *responsibility*, never *ownership*.
- **Assumptions vs. Inquiries:** When a request is genuinely ambiguous, stay in read-only analysis mode, propose concrete options, and wait for explicit approval before editing.
- **No Hallucinated Actions:** NEVER claim a file changed, a command ran, or a check passed without a confirming tool response in the current session.
- **Experimental Integrity:** NEVER fabricate missing artifacts, build outputs, STEP/STL files, validation reports, or numerical results. If required state or tooling is missing, stop and surface the gap directly.

---

## 2. Workspace Hygiene & Editing

- **No Root Clutter (`tmp/` only):** NEVER place temporary, debug, probe, or validation scripts in the repository root. All ad-hoc scripts live and run under `tmp/` (git-ignored) and are cleaned up when done.
- **No Inline-Code-in-Shell:** Disallow `python3 -c`, `node -e`, or `bash -c` with embedded script bodies for normal workflows — write a script under `tmp/` and run it cleanly to avoid quoting bugs and silent truncation.
- **Configuration Protection:** NEVER delete, rename, or modify `.env` or user-local config files (`local/print_profiles_user.json`, `local/presets.toml`, or legacy `print_profiles_user.json`) unless explicitly instructed.
- **No Agent Memory Stash:** Put user-requested deliverables in workspace paths (`tmp/`, `vibe_cading/`, `parts/`, `docs/`), never in internal agent memory paths.
- **Utility Reuse:** Before writing a new helper or geometric primitive, check `vibe_cading/geometry/` (`Solid`, `BBox`, `import_step`), `vibe_cading/tools/` (backend-neutral CLI utilities), and `vibe_cading/cq_utils.py` (shared CadQuery primitives). Save reusable helpers there rather than duplicating inline.
- **Native Edits Only:** Modify workspace files with native editing tools — NEVER override tracked files via bash (`cat << EOF`, `echo >`, `sed -i`).
- **Safe Terminal Process Kills:** Never use broad wildcard kills (`pkill node`, `killall python`, `kill -- -$$`). Target exact PIDs or specific ports (`fuser -k <port>/tcp`).
- **Never Leak Secrets:** Never echo, copy-paste, or interpolate literal secrets into commands, tool arguments, or chat output. Auto-export `.env` (`set -a && . ./.env && set +a && gh ...`) so tools read tokens from the environment.

---

## 3. Git & PR Invariants

Full clauses live in [vibe/references/git-and-pr-policy.md](references/git-and-pr-policy.md) — read it before creating/removing worktrees or performing any remote write (`git push`, release tags, multi-worktree/multi-repo writes), GitHub issue/PR comment or issue creation, cross-branch code port, force-push, branch deletion, PR open/merge, or session wrap-up sweep. Always-active invariants:

- **Worktrees (Always Isolated):** Never assume only one session is running. Keep the primary checkout clean on `main` (fast-forward only); do all write work, builds, tests, and scratch inside an isolated worktree at `.worktrees/<slug>` (`git worktree add .worktrees/<slug> -b <branch>` — one path component, no nesting, no symlinked `.worktrees/`). Before writing, confirm `git rev-parse --show-toplevel` equals that worktree; run Python/CLI commands with `PYTHONPATH` targeting the worktree (never the primary checkout); remove with `git worktree remove .worktrees/<slug>` on merge. *(Why: isolates concurrent sessions while keeping a standard single-clone repo root for tooling and rule discovery — see [lineage](INSTRUCTIONS-lineage.md).)*
- **Commits:** Do not commit unless explicitly asked in the **current turn**. Always stage explicit paths (`git add <file>`), never `git add .` / `-A` / `commit -a`.
- **Hard Destructive Bans:** NEVER force-push or delete `main` (or shared long-lived branches). NEVER force-push an active-review PR without explicit current-turn confirmation. NEVER delete an unmerged branch without explicit current-turn confirmation; autonomous deletion of a merged feature branch requires `git merge-tree --write-tree main <branch> == git rev-parse main^{tree}`. NEVER run `git clean` with doubled force (`-ff`, `-f -f`, `--force --force`) or `clean.requireForce=false` (it deletes every worktree under `.worktrees/` and its unpushed work), and never run `git worktree prune` while trees are being moved.
- **Remote Writes & GitHub Actions:** Pass explicit target flags (`--repo`, `git -C`) on multi-target write commands; perform an as-shipped read against the canonical remote source after pushes, tags, PRs, or comments; get explicit human approval before opening a new GitHub issue, mentioning uninvolved users, posting security-sensitive comments, or posting to an unpointed destination.
- **PR Flow:** Address PR review follow-ups inline on the same branch (see carve-outs in reference). Once an open, non-draft PR has authorized scope, a passing fresh-context [reviewer](agents/reviewer.md) verdict posted via `gh pr review --comment`, and all required CI checks green, squash-merge autonomously (`gh pr merge <num> --squash --admin`) and verify `MERGED` as-shipped — **except** policy-level changes (autonomy, review gates, licensing) and releases, which always require explicit human sign-off.
- **`TODO.md` (Backlog & Parking Lot):** Park non-immediate refactors and ideas under `## Session backlog / parking lot` in [TODO.md](../TODO.md). Commits touching only `TODO.md` push directly to `origin/main` without a PR.
- **Wrap-Up Sweep:** Delete only *this session's own* `tmp/` scratch; surface foreign `tmp/` files and aged (`> 30d`) accumulation to the human without auto-deleting them.

---

## 4. Execution, Validation & Debugging

- **Mandatory Execution & Static Linting:** Execute every newly written or modified script, CLI, or model check in the terminal and run static linters (`flake8`) before declaring completion. Verify edits persisted on disk before running critical checks, and dry-run all backwards-compatible targets when modifying shared dispatchers.
- **RCA-First Debugging (Read Code Before Hypothesizing):** For non-trivial OCCT/backend (`CadQuery`/`build123d`), structural, or pipeline failures: (1) read ~20 lines around the failing call site first — do not hypothesize from error text alone; (2) write the hypothesis in `tmp/active_bug_rca.md`; (3) write a minimal `tmp/` probe that distinguishes "hypothesis right" from "something else"; (4) if disconfirmed, return to step 1 at the next code site rather than tweaking probes; (5) fix the root cause only once proven.
- **Tunnel Vision Circuit-Breaker:** If you edit the same file more than twice for the same failing assertion, geometric mismatch, or boolean-cut artifact, STOP — do not make a third edit. Re-derive the root cause from first principles or escalate.
- **Detect-and-Surface a Needed Reframe (Frame-Check):** Choosing to reframe direction is the human's call; detecting and surfacing it is yours. If your next move is to normalize an anomaly or footnote it as a caveat ("this does NOT validate Y") so you can keep pursuing the current frame — and Y is plausibly more important than the current question — pause and surface Y as an explicit fork rather than presenting only mechanism-variations inside one frame. *(Why: a cross-host determinism investigation almost bypassed wrong host inputs by normalizing them — see [lineage](INSTRUCTIONS-lineage.md).)*
- **Fast-Feedback Gate vs. Representative-Scale Verification:** NEVER use full `tests/test_topology.py` or full-reference `boolean_diff.py` as iterative debugging loops — isolate first with fast targeted tools (`preview.py`, `section_slicer.py`, `tmp/` probes). Conversely, before merging any new model class, `build.toml` preset change, or export/build-pipeline change, run the real representative-scale path (`pytest tests/test_topology.py` / full `boolean_diff.py` / CI suite) at least once pre-merge; fast probes do not substitute for sign-off.
- **Entry-Point Full-Execution Probe:** Whenever a requirement or design asserts a wall-time, memory, or CI-duration budget at a named CLI/entry point, ground it *before* locking the budget by timing the real end-to-end command once — never by summing isolated component timings.
- **A Check That Cannot Fail Is Not A Check (state the falsifier first):** Before citing any test, probe, or metric as evidence, state what achievable result would falsify the claim. Decorative assertions that cannot fail must not be cited. *(Why: `assert seated_interference > 0.0` certified a non-engaging latch for 25 rounds — see [lineage](INSTRUCTIONS-lineage.md).)*
- **Functional Claims Need Kinematic Evidence, Never Shape Evidence:** For mechanisms (latches, snaps, joints, press-fits), verify displacement along the working axis: (1) ≈ 0 seated interference *and* > 0 interference along the removal/release path (static seated interference alone is a collision); (2) silhouette/reference match is not evidence of function. **Ratchet corollary:** widening a tolerance bound or re-justifying a stubborn residual across rounds signals a wrong premise — question the premise instead.
- **Verification Samples Must Be Chosen By The Data:** On any continuum (cross-section station, angle, Z slice), sweep and rank every station and inspect the worst — never hand-pick a flattering station. *(Why: hand-picking a hook's centreline missed edge defects — see [lineage](INSTRUCTIONS-lineage.md).)*
- **Positive Control Before Any Absence Claim:** Any probe reporting "nothing found" (zero interference, no collision, empty set) MUST first demonstrate it reports *something* on a known-present control — especially for untested `tmp/` scripts. *(Why: a mis-oriented `XZ` workplane probe fabricated `0.000 mm³` interference while the real barb interfered by 3.701 mm³ — see [lineage](INSTRUCTIONS-lineage.md).)*
- **Wire-Format Contract Verification:** Before writing code consuming STEP tools (`--json`), `engine_api` contracts, or external libraries, run the producer once on a real input and inspect raw output rather than guessing field names or axis conventions.
- **Cross-Host Reproducibility Verification:** Any `committed == regenerable` gate (such as visual-contract freshness) must be certified on a different host or in CI, not only a same-machine worktree that shares host fonts and OCCT builds. *(Why: PR #19 passed 9/9 locally but failed 6/9 in CI from host font drift — see [lineage](INSTRUCTIONS-lineage.md).)*
- **Anti-Loop, No Duct-Tape, Defense-in-Depth & Cost Discipline:** Never brute-force retry loops or apply hacky patches (no ad-hoc `pip install` inside containers); fix root causes and leave behind a durable guard (topology assertion, regression test, or pitfall entry). Comment *why* non-obvious overcuts, datums, or step counts exist. State the predicted worst-case cost before marking any concern "non-blocking" or deferring it.

---

## 5. Workflow, Subagents & Review Gates

Full specification: [docs/agentic-workflow.md](../docs/agentic-workflow.md). This repo uses a **functional 2-seat + ad-hoc workers** workflow rather than multi-role personas (`admin`/`designer`/`tl`/`developer` are retired — see [lineage](INSTRUCTIONS-lineage.md)).

### Seats & Capability Tiers

- **Main Agent (`strong`):** Runs the primary loop with the user — requirements clarification, domain/CAD design, code architecture, implementation, validation, session wrap-up, and instruction maintenance — governed by **phase gates**, not persona walls.
- **Independent Reviewer ([vibe/agents/reviewer.md](agents/reviewer.md), `tier: strong`):** The **sole shipped subagent persona**. Spawned in a fresh context as an adversarial verifier for PR diffs, large architectural briefs, and instruction-graph changes.
- **Ad-Hoc Scouts & Workers (no persona file — name the tier explicitly on every spawn):**
  - `cheap`: read-only file search, log/artifact scans.
  - `mid`: verbose STEP/STL or reference digests, mechanical multi-file edits, parallel independent implementation slices.
  - `strong`: integrity-critical non-role work, or escalating a `mid` **work** seat that returned low-confidence/contradictory output (re-spawn on `strong` with the same brief plus a pointer to the first attempt's artifact).
  - Never omit the tier on an ad-hoc spawn (omission silently inherits the orchestrator's tier). For `reviewer.md`, use its pinned `strong` tier. Raising a seat to a tier your host places *above* `strong` (if offered) is a human-gated, per-seat grant, never the author's option.

### Subagent Discipline & Fresh-Context Isolation

- **No Self-Review & Fresh-Context Isolation for Reviews:** An author never signs off on their own integrity gate. Every `reviewer` spawn MUST: (1) read [vibe/agents/reviewer.md](agents/reviewer.md) cold without orchestrator framing; (2) receive **only** the artifact/diff paths under review — NEVER dialog logs, author hypotheses, "what to look for" hints, or prior review findings. If a reviewer drifts or issues `BLOCK`, fix and spawn a **new** fresh reviewer (never reuse or escalate a review seat with prior findings).
- **Pre-Write Grep & Outcome-Write Contract:** When a subagent writes to an existing file, instruct it to grep for its target heading first (avoiding duplicates) and persist its outcome (brief, RCA, review verdict, or blocker note) to disk *before* returning — the file is the source of truth, not the summary message.
- **Source-Grounded Summarization:** Before making a content claim about a subagent-analyzed artifact to the user, open the source artifact yourself (verdict relays such as "reviewer returned APPROVE" are exempt).
- **Conserve Context Window:** Delegate noisy multi-file reads, STEP dumps, or >~2 chained exploration calls to ad-hoc subagents so the main context stays lean; prefer ≤1-line pointers over restating rules inline; keep user decision pings field-structured and scannable in <30 s.

### Task Tracks & Phase Gates

1. **Trivial / Clear Fix:** Implement → validate → open PR → 1 fresh-context `reviewer` → autonomous merge (per [git-and-pr-policy.md](references/git-and-pr-policy.md)).
2. **Everyday Non-Trivial Part / Feature:** Align on requirements & key dimensions in chat and get the user's explicit go-ahead before coding (formal design briefs in `docs/design_plans/` and git-tracked `visual_contracts/*.svg` are **optional** for Track 2) → implement, run DfAM-FDM ([vibe/skills/dfam-fdm/SKILL.md](skills/dfam-fdm/SKILL.md)), inspect shaded PNG sheet (`render_png.py --sheet`) & unit tests (refresh any *existing* registered visual contract if modified) → PR + 1 fresh-context `reviewer` → autonomous merge. *(Why: headless shaded PNG sheets + `dfam_check.py` + fresh-context review catch geometry/orientation bugs directly in chat without Track 2 brief/SVG boilerplate — see [lineage](INSTRUCTIONS-lineage.md).)*
3. **Large Architectural / Shared-Contract / Multi-Part Assembly / Multi-PR Change:** Write design brief in `docs/design_plans/` ([_template_design.md](templates/_template_design.md); optional requirements via [_template_requirements.md](templates/_template_requirements.md); visual-contract SVG optional) → **1 fresh-context `reviewer` (`strong`) pre-code check** → **Human Design Gate** → implement & validate → PR + 1 fresh-context `reviewer` → autonomous merge.
4. **Instruction-Graph Changes (`AGENTS.md`, `vibe/`, `docs/agentic-workflow.md`):** Skip requirements/design briefs; **1 fresh-context `reviewer` (`strong`) before commit** for any new rule, new file, or section reshape (in-place wording/typo/pointer fixes commit directly). **Policy-level changes (autonomy, review gates, licensing) require explicit human sign-off before landing.** Keep at most **one line** of *why* inline for new rules and record full provenance in [vibe/INSTRUCTIONS-lineage.md](INSTRUCTIONS-lineage.md) in the same commit.

### General Workflow Rules

- **Human Authority:** The human contributor owns backlog prioritization (PM), project policy, licensing, releases, public `build.toml` preset registrations, destructive git actions, and human design gates.
- **Knowledge Base & Meta-Investigation First:** Check `docs/` before assuming domain dimensions/conventions; read active instruction files before proposing workflow/instruction changes.
- **Artifact-Driven Handoffs:** Capture non-trivial RCAs or plans in `tmp/` or `docs/design_plans/` rather than relying on verbal handoffs.
- **Principled-Over-Expedient Default:** When a principled path (fresh-context review, shaded PNG + DfAM verification, branch+PR) costs ≤~1 hour extra with no material resource cost, choose it and declare it; pause only for large cost gaps, irreversible actions, genuine ambiguity, shared-state risk, or explicit human gates.
- **Proactive Escalation:** Halt and escalate to the human if blocked by undocumented behavior, repeated failures, or systemic instruction gaps — do not guess.

---

## 6. Project Conventions (Vibe-Cading)

### Purpose, Environment & Hard Constraints

- **Purpose:** Parametric 3D Code-CAD engine and engineering-skills toolkit built for AI agents on OCCT — exposing a backend-neutral `Solid` API for common machinery components (screws, nuts, gears, joints, enclosures) and RC-to-Lego Technic adapters. Most existing models are backed by **CadQuery** (planned for deprecation in favor of **`build123d`**); prefer **`build123d`** for new models (when `build123d` is available, or in the `build123d` Docker target). *(Why: converges onto one VTK-free OCCT stack while keeping existing models intact — see [lineage](INSTRUCTIONS-lineage.md).)*
- **Environment:** Standalone Linux/Docker CLI (`docker/Dockerfile` multi-stage `cadquery` default & `build123d` target, `docker/compose.yaml`, no IDE required; default `cadquery` dependency, optional extras `.[build123d]` and `.[mcp]`). Use system `python3` directly — do **not** create or activate a virtualenv.
- **Units & Grid:** All units are **millimeters (mm)** — never scale exported STEP/STL files. Lego Technic holes align to the **8 mm stud grid**; standard Technic dimensions live in `vibe_cading/lego/constants.py` and [docs/lego-technic.md](../docs/lego-technic.md).

### Code Quality & Open-Source Standards

- **Fundamental Geometry, Zero Magic Numbers:** Derive dimensions from parameters or centralized kernel-free constants (`lego/constants.py`, `mechanical/screws/constants.py`). Anchor components to logical origins (`(0, 0, 0)` at primary mating face, rotation axis, or flat print bed) and scale cleanly — no parameter-specific clipping boxes or arbitrary shifts.
- **Object-Oriented Component API & Intuitive Parameters:** Public geometry returns **`vibe_cading.geometry.Solid`** (never raw `cq.Workplane`, `build123d.Part`, or `OCP.TopoDS_Shape`); structural contracts live in `vibe_cading/protocols.py` (`PartProtocol`, `CutterProtocol`, `ScrewProtocol`, `NutProtocol`, `JointProtocol`, `FastenerDriveProtocol`, `AssemblyPiece`). Positive geometry exposes read-only `.solid -> Solid`; subtractive cutters expose `.to_cutter(profile: ProfileSpec = None) -> Solid` (pure cutters like `FastenerDriveProtocol` expose only `.to_cutter()`); joints also expose `.male(overlap) -> Solid` — there is **no** `.female()`. All classes use strict type hints, a top-level docstring declaring what `(0, 0, 0)` represents, and intuitive parameter signs/names (avoid inverted logic or double-negative clearances — e.g. a positive `clearance` parameter widens fit without forcing users to pass negative numbers).
- **Tolerance Profiles:** Never hardcode magic clearances inside cuts. Accept `profile: ProfileSpec = None` (`ToleranceProfile | str | None`) and resolve tolerances via `vibe_cading.print_settings.resolve_profile(profile)` (`get_profile(name)` for name-only lookup; `vibe_cading/print_profiles.json` merged with untracked `local/print_profiles_user.json`; `.env` `PRINT_PROFILE` sets the fallback). When both `__init__` and `.to_cutter()` accept `profile`, call-time overrides constructor overrides default.
- **Backend Isolation & Interop:** Keep `vibe_cading/design/`, `vibe_cading/geometry/`, `vibe_cading/protocols.py`, `vibe_cading/print_settings.py`, `vibe_cading/tools/`, `vibe_cading/mcp/`, and package `__init__.py` modules free of `cadquery`/`build123d` imports — and keep `vibe_cading/design/`, `vibe_cading/geometry/glb.py`, `vibe_cading/print_settings.py`, `vibe_cading/lego/constants.py`, and `vibe_cading/mechanical/screws/constants.py` strictly free of `OCP`, `trimesh`, and `manifold3d` (use PEP 562 lazy `__getattr__` re-exports in package `__init__.py`; CI-enforced via `vibe_cading/tools/check_backend_isolation.py`). Convert at boundaries via `Solid.from_native()` / `.to_cadquery()` / `.to_build123d()` / `.to_ocp()`. *(Why: keeps zero-CadQuery `build123d` installs, zero-`OCP` downstream contract consumers, and backend migrations friction-free — see [lineage](INSTRUCTIONS-lineage.md).)*
- **OCCT Performance & Robustness:** Prefer 2D sketch/profile extrusion (e.g. CadQuery `Workplane.polyline().extrude()`, `build123d` `BuildSketch` + `extrude`) over chains of 3D booleans; extend subtractive cutters beyond the **waste/void** boundary only (never unchecked occupied space); assert single-solid topology (`assert result.solid_count == 1`) on monolithic parts.
- **Deep-Modules — Dual-Lens Rule:** Before deleting or simplifying a base class/protocol, evaluate **both** *maintainer-locality* (internal callers) and *contributor-locality* (external OSS contributors implementing `Protocol`/`ABC` extension contracts). Keep observability, versioning, security, cold-start, and contributor-extension seams even with few internal callers; prefer **repair** or `typing.Protocol` over **remove** when contracts drift.

### Standing Operational Triggers

- **CAD Geometry, Cutters, Assemblies & Sweeps:** Read [vibe/references/cad-pitfalls.md](references/cad-pitfalls.md) before writing/debugging geometry and [vibe/skills/dfam-fdm/SKILL.md](skills/dfam-fdm/SKILL.md) for any FDM-printed part (plus the matching stack adapter: `cadquery.md` or `build123d.md`).
- **Previews, Visual Contracts & STEP/STL RE:** Read [vibe/references/step-and-validation.md](references/step-and-validation.md). Existing contracts registered in [visual_contracts.toml](../visual_contracts.toml) remain CI-enforced (`check_visual_contract_freshness.py`) and must be refreshed via `--update` when changing their visible geometry; adding new visual-contract SVGs is **optional** for Track 2 parts (use `fdm_standard`, tag `backend = "build123d"` for `build123d` models, and `labels = false` when engraving text if adding one).
- **Chat-Native Visual Proof (Standing Instruction):** Read [vibe/references/viewer-and-demos.md](references/viewer-and-demos.md). Never import `ocp_vscode` anywhere under `vibe_cading/` or `parts/`, and never add `if __name__ == "__main__":` blocks in `vibe_cading/` (excluding `vibe_cading/tools/`) or `parts/` (both CI-enforced). **After every model/geometry change**, render a headless shaded contact sheet (`vibe_cading/tools/render_png.py <target> --sheet`, or `preview.py --format sheet`; in VTK-less `build123d` installs, inspect `preview.py` SVGs + `render_3d.py` HTML/GLB instead) and visually inspect the output (plus `section_slicer.py` for blind holes/internal cavities, and `vibe_cading/tools/render_3d.py` when zero-server interactive 3D orbiting is helpful or requested) — delegation to a subagent does **not** discharge visual inspection from the reporting agent. *(Why: replaces IDE-coupled `ocp_vscode` with headless, server-free chat verification — see [lineage](INSTRUCTIONS-lineage.md).)*
- **Exporting Models — Confirm Profile / Filament First:** Whenever the user asks to export a printable model (`STEP`/`STL`, `export.py`, `render_3d.py --export`, `preview.py --export`, or `export_step`/`export_stl`) and has not explicitly named a tolerance profile or filament in the current request, resolve available profiles and the active default **from the export cwd/env** (`PRINT_PROFILE` env → `.env` → `fdm_standard`; merged shipped + resolved user `local/print_profiles_user.json`) and ask which profile/filament to use before exporting (confirm before delegating and pass it explicitly in any worker brief). If the named filament has no matching profile key, stop and ask whether to pick a listed profile or calibrate one (`vibe_cading/tools/calibrate.py`) rather than letting an unknown name fall back to `fdm_standard` with a warning. Always pass the confirmed profile explicitly (`--profile <name>` / `PRINT_PROFILE=<name>` for unpinned targets, or explicit `profile=`/`material=` for classes/presets that pin a literal default and ignore `PRINT_PROFILE`; surface any pinned targets before exporting). Exempt only canonical visual-contract SVGs (always `fdm_standard`) and calibration gauges whose constructors take no `profile` (e.g. `tolerance_gauge.py`, `mechanical/calibration/profile_calibration_gauge.py`, `mechanical/calibration/m3_*_gauge.py`, `lego/axle_hole_gauge.py`; `lego/axle_cross_hole_gauge.py` reads `profile.slip.radial` and is **not** exempt). *(Why: prevents exporting printable parts under a stale cwd default or wrong-filament profile — see [lineage](INSTRUCTIONS-lineage.md).)*
- **Public `build.toml` Presets — Explicit Registration Only:** Root [build.toml](../build.toml) is a curated public example preset registry (personal presets live in gitignored `local/presets.toml`). NEVER add a `[presets.<id>]` entry to [build.toml](../build.toml) without explicit user approval; propose the TOML block and wait for confirmation.

### Workspace Initialization

1. Create `tmp/` if missing (git-ignored, per worktree).
2. Non-secret user files (`print_profiles_user.json`, `presets.toml`) live in gitignored `<primary_checkout_root>/local/` (shared automatically across all linked `.worktrees/<slug>` worktrees and Docker bind-mounts; XDG `${XDG_CONFIG_HOME:-~/.config}/vibe-cading/` serves only as fallback for wheel-only installs outside a checkout). If missing, copy `print_profiles.json.example` → `<primary_root>/local/print_profiles_user.json` (never overwrite an existing calibrated profile).
3. For `.env` (per worktree — never symlink across worktrees): on a fresh clone copy `.env.example` → `.env`; in a new worktree, **prefer file-copying** the primary checkout's `.env` (`cp`, without echoing secrets) so both `gh` and Python (`PRINT_PROFILE`) work automatically. If you instead source the primary checkout's `.env` by path for `gh`, also set `VIBE_ENV_PATH=<primary>/.env` (or `PRINT_PROFILE`) for Python/CLI runs so builds do not silently fall back to `fdm_standard`.
4. For `gh` CLI calls, authenticate via `set -a && . <path-to-.env> && set +a && gh ...` (never `gh auth login`, never `export $(grep ... | xargs)`).

### Reference-Doc Freshness

1. **Per-PR CI gate:** `python3 vibe_cading/tools/check_doc_links.py` fails on broken relative links in tracked docs.
2. **Triggered sweep:** Whenever a PR changes constants (`lego/constants.py`), `vibe_cading/tools/*` CLI paths, public classes/methods, or `print_settings.py`, refresh every citing reference doc (`README.md`, `docs/{lego-technic,print-tolerances,screws}.md`) in the same PR, and run a full sweep before releases ([docs/releasing.md](../docs/releasing.md)). *(Why: a 2026-06-20 audit caught accumulated wrong dimensions, dead links, and renamed methods — see [lineage](INSTRUCTIONS-lineage.md).)*

### Licensing & Open Source

- **Apache-2.0 SPDX Headers:** Every new `.py` file under `vibe_cading/` (including `vibe_cading/tools/`) and `examples/` MUST carry `# SPDX-License-Identifier: Apache-2.0` near the top of the file (CI-enforced via `vibe_cading/tools/check_license_headers.py`; empty `__init__.py` exempt; `parts/` optional).
- **Release Versioning:** `pyproject.toml` `[project].version` is the SemVer source of truth (`vibe_cading.__version__`), bumped in the **same PR** that changes public API; `vibe_cading.__commit__` is build provenance. Full process: [docs/releasing.md](../docs/releasing.md).
