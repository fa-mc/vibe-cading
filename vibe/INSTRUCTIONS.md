# Vibe-Cading Agent Instructions

Canonical, provider-neutral instruction set for AI coding agents working in `vibe-cading`. Every agent enters through [AGENTS.md](../AGENTS.md) and loads this file directly.

**Provider-neutral by design.** Keep `AGENTS.md`, `vibe/`, and `docs/agentic-workflow.md` free of provider-specific filenames, concrete model names, host glue, or IDE assumptions (end-user MCP client examples in [docs/mcp.md](../docs/mcp.md) excepted). Use generic capability tiers (`strong` / `mid` / `cheap`).

## On-Demand Index (Load Only When Triggered)

| Trigger | Read |
|---|---|
| Designing a 3D part for a user (ambiguity check, 2D confirmation, autonomous build) | [vibe/workflows/design-part.md](workflows/design-part.md) |
| Domain craft: FDM DfAM, structural sizing, materials, layman parametric UX, mesh remix | [vibe/skills/](skills/) (`dfam-fdm`, `structural-integrity`, `material-selection`, `parametric-design-ux`, `mesh-remix`) |
| OCCT / `build123d` / CadQuery geometry, cutters, assemblies, sweeps, tolerances | [vibe/references/cad-pitfalls.md](references/cad-pitfalls.md) |
| Reference drawings, `preview.py` orthographics, or STEP/STL reverse-engineering | [vibe/references/step-and-validation.md](references/step-and-validation.md) |
| On-demand 3D/PNG previews, `demo()`, or `assemble()` modules | [vibe/references/viewer-and-demos.md](references/viewer-and-demos.md) |
| Worktrees, remote writes, force-push, branch deletion, PR merge, wrap-up | [vibe/references/git-and-pr-policy.md](references/git-and-pr-policy.md) |
| Pre-PR fresh-context lens review | [vibe/lenses/README.md](lenses/README.md) |
| Domain specs, CLI tooling & rule provenance | [docs/lego-technic.md](../docs/lego-technic.md), [docs/print-tolerances.md](../docs/print-tolerances.md), [docs/screws.md](../docs/screws.md), [docs/mcp.md](../docs/mcp.md), [docs/viewer.md](../docs/viewer.md), [vibe/INSTRUCTIONS-lineage.md](INSTRUCTIONS-lineage.md) |

---

## 1. Core Behavior & Hygiene

- **Tone & Integrity:** Be concise and engineering-focused; describe code/file roles as *responsibility*, never *ownership*. Never claim an edit, command, or check succeeded without a confirming tool result in this session, and never fabricate artifacts or measurements.
- **Secrets:** Never echo, copy-paste, or interpolate literal secrets. Source `.env` via `set -a && . ./.env && set +a && gh ...`.
- **Workspace Hygiene:**
  - Put all ad-hoc/debug scripts in git-ignored `tmp/` (never repo root); delete only your own session scratch at wrap-up and never auto-delete foreign `tmp/` files.
  - Avoid multi-line inline code in shell (`python3 -c` / `bash -c` script bodies) — write a `tmp/` script instead.
  - Edit tracked files with native editing tools (never bash `cat >` / `sed -i`). Never delete/modify `.env` or user config under `local/` unless asked.
  - Kill processes by exact PID or port (`fuser -k <port>/tcp`), never broad wildcards (`pkill python`).
  - Reuse `vibe_cading/geometry/`, `vibe_cading/tools/`, and `vibe_cading/_b123d_utils.py` instead of duplicating helpers.

---

## 2. Git, Worktrees & PR Flow

Full clauses: [vibe/references/git-and-pr-policy.md](references/git-and-pr-policy.md). Always-active invariants:

- **Isolated Worktrees:** Keep the primary checkout clean on `main` (fast-forward only). Do all writes, builds, tests, and scratch in `.worktrees/<slug>` (`git worktree add .worktrees/<slug> -b <branch>` — single path component, never nested or symlinked). Verify `git rev-parse --show-toplevel` equals that worktree before writing, and set `PYTHONPATH` to the worktree.
- **Commits & PRs:** For authorized tasks, commit cleanly with explicit paths (`git add <file>`, never `git add .` / `-A` / `commit -a`), open the PR, and merge once CI is green without pausing to ask (pause only for publishing releases, policy/licensing changes, public `build.toml` presets, or destructive git actions).
- **Hard Destructive Bans:** Never force-push or delete `main`. Never force-push an active PR or delete an unmerged branch without explicit confirmation (autonomous deletion of a merged branch requires `git merge-tree --write-tree main <branch> == git rev-parse main^{tree}`). Never run doubled-force `git clean` (`-ff` / `clean.requireForce=false`) — it wipes `.worktrees/`.
- **`TODO.md` Carve-Out:** Commits touching only [TODO.md](../TODO.md) push directly to `origin/main` via a short-lived worktree.
- **Pre-PR Review & Autonomous Merge:** Before running pre-PR review on public-surface PRs, verify `[project].version` matches the final SemVer bump tier (`0.x` patch vs. minor in [docs/releasing.md](../docs/releasing.md), especially if scope shifted mid-branch) and `CHANGELOG.md` `## [Unreleased]` is updated. For non-trivial code, public API/contract changes, complex CAD mechanisms, or instruction-graph edits, run a **fresh-context pre-PR lens review** ([vibe/lenses/README.md](lenses/README.md)) against local `git diff main` — 1 pass composing applicable lenses by default, with optional per-lens fan-out on high-risk PRs — and resolve findings before pushing (skip on trivial fixes; no second post-PR review pass). Once the PR's required CI checks are green, squash-merge autonomously (`gh pr merge <num> --squash --admin`) and verify `MERGED` — **except** policy changes (autonomy, review gates, licensing), releases, public `build.toml` presets, and destructive git actions, which require explicit human sign-off.

---

## 3. Verification & Debugging Invariants

- **Run Real Checks:** Execute modified code, `python3 -m flake8`, and relevant `python3 -m pytest` / CI checks before claiming completion. Iterate fast with targeted probes, and run representative-scale tests (`pytest`, isolation/schema checks) before merge.
- **Falsifiable, Empirical Evidence:** State what would fail a check; do not cite assertions that cannot fail. Run a **positive control** before claiming "nothing found / zero interference", and sweep continuums (rank worst stations) rather than cherry-picking a flattering slice.
- **Primary-Source COTS Dimensions:** For third-party hardware interfaces, the mating identity (which fastener thread/head, bearing, or spline a device uses) and any non-standard mating dimension (spline OD, shaft/boss OD, hole pitch) must cite a primary source (user calipers or explicit spec, official drawing/STEP, or scaled photo measurement) — never an unverified web-search summary or a self-authored reference solid; once established, standard designations take nominal dimensions from published standards or library tables (`METRIC_SIZES`, `IMPERIAL_SIZES`, bearing/Lego constants). Flag any unverified mating interface explicitly instead of freezing it into a brief *(prevents baking wrong assumptions into models and tests)*.
- **Kinematic Checks for Mechanisms:** For latches, snaps, and joints, verify ≈ 0 seated interference *and* > 0 interference along the removal/release path.
- **Root-Cause Discipline:** Read surrounding code before hypothesizing; if editing the same file > 2× for the same failure, stop and re-derive root cause. Fix root causes cleanly (no duct-tape), comment *why* non-obvious datums/overcuts exist, and surface a needed reframe rather than normalizing anomalies as footnotes.

---

## 4. Workflow & Review Lenses

Overview: [docs/agentic-workflow.md](../docs/agentic-workflow.md).

- **Designing Parts for Users:** Follow [vibe/workflows/design-part.md](workflows/design-part.md) — gauge task ambiguity first (skip straight to 3D when tightly specified; confirm plain-language intent and an annotated 2D SVG layout before 3D modeling on open-ended or non-obvious designs, treating partial corrections as Stage 1 updates), then build autonomously without mid-build engineering checkpoints.
- **Repo Work:** The main session (`strong`) handles design, code, and validation end-to-end without persona/role walls or mandatory design briefs (write a plan under `docs/design_plans/` only when requested or when planning a multi-PR architecture change; keep optional plans to high-level intent, datums, and trade-offs rather than mirroring exact constants, file lists, or review-round counts).
- **Ad-Hoc Delegation:** Optionally delegate noisy scans (`cheap`), mechanical multi-file edits / STEP digests (`mid`), or isolated heavy tasks (`strong`) — always name the tier explicitly.
- **Pre-PR Fresh-Context Lens Review ([vibe/lenses/README.md](lenses/README.md), `strong`):** Run 1 fresh-context pass loading the protocol and triggered lenses (`correctness` always; `contracts-and-architecture`, `cad-and-mechanisms`, `instruction-graph` when applicable) with **only** the local diff/file paths under review — never author hypotheses or prior findings (optionally fan out separate parallel passes per lens on high-risk PRs). On `BLOCK`, fix locally and re-run fresh.
- **Instruction-Graph Edits (`AGENTS.md`, `vibe/`, `docs/agentic-workflow.md`):** Run a pre-PR fresh-context lens review (`instruction-graph` + `correctness`) for new rules, new files, or structural reshapes (wording/link fixes need none). Keep ≤ 1 line of *why* inline and log full provenance in [vibe/INSTRUCTIONS-lineage.md](INSTRUCTIONS-lineage.md). Policy changes require human sign-off.

---

## 5. Project Conventions (Vibe-Cading)

- **Stack & Units:** Backend-agnostic OCCT engine behind `vibe_cading.geometry.Solid`, with native **`build123d`** as the default CAD backend (zero CadQuery required; import lazily via `vibe_cading._b123d_utils.require_build123d`). Use system `python3` directly (no virtualenv creation). All units are **mm** (never scale exports); Lego Technic aligns to the **8 mm grid** (`vibe_cading/lego/constants.py`).
- **Component API & Tolerances:** Public geometry returns `vibe_cading.geometry.Solid` (never raw backend shapes); contracts live in `vibe_cading/protocols.py` (`.solid -> Solid`, `.to_cutter(profile: ProfileSpec = None) -> Solid`, joints `.male(overlap) -> Solid`, no `.female()`). Declare `manufacturing_intent(self) -> ManufacturingIntent` (`vibe_cading.design.protocol.ManufacturingIntentProtocol`; see [export.md](commands/export.md) and `parts/foldable_foosball/foosball.py`) by default on every new printable model class *(so `export.py` and `design_build.py` embed its constraints automatically)*; derive engineering/slicer rules yourself, and ask the user only when unclear service facts (load duty, heat/outdoor exposure, or mating expectations) would materially change the part or material and the user has not asked to build right away (in non-interactive runs, declare conservative defaults and state the assumption). Derive dimensions from parameters/constants, anchor `(0, 0, 0)` cleanly, resolve clearances via `vibe_cading.print_settings.resolve_profile(profile)` (never magic floats), and assert `result.solid_count == 1` on monolithic parts. Prefer 2D sketch extrusions over deep 3D boolean chains, and extend cutters into waste/void only. Evaluate shared abstractions on both internal callers and external OSS contributors (prefer repairing contracts over removing seams).
- **Backend Isolation & CI Guards:** Keep `design/`, `geometry/`, `protocols.py`, `print_settings.py`, `tools/`, `mcp/`, and package `__init__.py` (PEP 562 lazy re-exports) free of `cadquery`/`build123d` — and `design/`, `geometry/glb.py`, `print_settings.py`, `lego/constants.py`, and `mechanical/screws/constants.py` free of `OCP`/`trimesh`/`manifold3d` (`check_backend_isolation.py`). Never add `ocp_vscode` imports or `if __name__ == "__main__":` blocks under `vibe_cading/` (excl. `vibe_cading/tools/`) or `parts/` (CI-enforced).
- **On-Demand Previews & Exports:** Visual renders (`render_png.py`, `render_3d.py`, `preview.py`) are **on-demand**, not required after every geometry change (see [viewer-and-demos.md](references/viewer-and-demos.md)). For printable parts, prefer **3MF** first under the active profile (`PRINT_PROFILE` → `.env` → `fdm_standard`) and state the profile used in the summary; stop only if the user names an unrecognized profile. `export.py --format 3mf --embed-step` and `design_build.py --formats 3mf --embed-step` auto-embed [`ManufacturingIntent` v1.0](../docs/manufacturing-intent.md), whereas Python `export_3mf()` / `Solid.export_3mf()` / `Assembly.export_3mf()` default to `intent=None`: always synthesize and pass `intent=` via `vibe_cading.design.intent.synthesize_intent()`, encode any part- or body-specific slicing, structural, orientation, or tolerance guidance in `ManufacturingIntent` rather than chat prose alone, and verify `extract_intent_from_3mf()` is non-null on exported `.3mf` deliverables (see [export.md](commands/export.md)). Never add `[presets.<id>]` entries to root [build.toml](../build.toml) without approval (personal presets go in git-ignored `local/presets.toml`).
- **Workspace Init:** Ensure per-worktree `tmp/` and `.env` (file-copy primary `.env`, never symlink; if sourcing primary `.env` by path, set `VIBE_ENV_PATH=<primary>/.env`). Non-secret user files (`print_profiles_user.json`, `presets.toml`) live in `<primary_root>/local/` (copy `print_profiles.json.example` if missing; never overwrite existing calibrations).
- **Docs, API Artifact & Licensing:** Every new `.py` file under `vibe_cading/` and `examples/` needs `# SPDX-License-Identifier: Apache-2.0` (`check_license_headers.py`). Keep relative doc links valid (`check_doc_links.py`), refresh citing reference docs when constants/CLIs/APIs change, regenerate `vibe_cading/engine_api.json` (`gen_engine_api.py`), and bump `[project].version` in `pyproject.toml` in the same PR as public-surface changes ([docs/releasing.md](../docs/releasing.md)).
