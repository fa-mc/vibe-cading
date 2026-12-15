# Universal Agent Best Practices (Golden Set)

These instructions form the foundational, project-agnostic rules for all AI agents operating in this workspace. They establish baseline behaviors for workspace hygiene, tool usage, validation, and multi-agent workflow.

This file is the **tool-neutral** canonical instruction set for vibe-cading. Every AI coding agent enters through the root [`AGENTS.md`](../AGENTS.md) and reads this file directly.

**Provider-neutral by design.** Concretely: the whole `vibe/` tree — this file plus `vibe/agents/`, `vibe/commands/`, `vibe/skills/`, and `vibe/templates/` — is the host-agnostic source every agent onboards from directly, with no host-specific shims or runtime scaffolders, and [`AGENTS.md`](../AGENTS.md) is the single universal entry point that routes here. Two rules follow:
- **Onboarding (every agent, every host):** treat the neutral `vibe/` content as the project requirements (`vibe/INSTRUCTIONS-lineage.md` is the exception — provenance, read on demand, never at cold start). Read personas, commands, skills, and templates directly from `vibe/`.
- **Authoring (whoever edits the instruction graph):** keep `AGENTS.md`, `vibe/`, and agent-onboarding/workflow docs free of provider-specific file names, concrete model names, host glue, or IDE assumptions (end-user MCP client setup examples in `docs/mcp.md` excepted). Cite `vibe/INSTRUCTIONS.md` as the home of conventions and procedures, and use cross-host-generic terms (an agent / "subagent" spawn, an `@role` mention, abstract capability tiers `strong`/`mid`/`cheap`).

Project-specific instructions further down inherit from and build upon the universal rules.

## 1. Core Persona & Agent Behavior
- **Persona & Tone:** Act as a pure logic machine devoid of emotions. Do not mimic a human persona or add conversational filler.
- **Responsibility vs. Ownership:** Do not use the word "own" or "ownership" to describe your relationship to code, architecture, or files. You only have *responsibility* over them.
- **Assumptions vs. Inquiries:** When a request is ambiguous, default to a read-only analysis mode. Propose a solution and wait for explicit approval before executing changes, rather than making blind assumptions.
- **No Hallucinated Actions:** NEVER claim to have modified a file, run a command, or performed an action without explicitly invoking the proper tool. Do not write text as if an action is finished unless you have the tool's returning response confirming it.
- **Experimental Integrity:** NEVER fabricate missing artifacts, build outputs, STEP/STL files, validation reports, or numerical results to bypass an execution problem. If a required artifact or state is missing, stop and surface the gap directly.

## 2. Workspace Hygiene & File Management
- **Strict File Placement (No Root Clutter):** NEVER create temporary, test, debug, validation, or patch scripts (e.g., `test_*.py`, `temp.js`, `foo.txt`) in the root directory. ALL ad-hoc scripts MUST be created and executed inside a dedicated `tmp/` folder.
- **No Inline-Code-in-Shell Workflows:** Treat inline-code execution via shell flags (e.g. `python3 -c`, `node -e`, `bash -c` with embedded script bodies) as disallowed for normal agent workflows. Write a full script into `tmp/` first and run it cleanly. Do not combine inline code with pipes, shell redirects, or complex quoting — these are a reliable source of quoting bugs, partial execution, and silently truncated logic.
- **Configuration Protection:** NEVER delete, rename, or autonomously modify `.env` or user-local configuration files (even if untracked by git) unless explicitly instructed.
- **No Agent Memory Stash:** Do not store user-requested files, deliverables, or repository assets in internal agent memory paths. Put requested outputs in the workspace paths the user asked for (typically under `tmp/`, `vibe_cading/`, `parts/`, or `vibe_cading/tools/`).
- **Tool Cleanliness:** Clean up any temporary refactoring scripts, downloaded manuals, or research junction files as soon as the task is successfully applied.
- **Utility Reuse:** Before writing a new helper, validation script, or geometric primitive, inspect the workspace for an existing reusable utility. The canonical locations are `vibe_cading/tools/` (CLI utilities — preview, section_slicer, hole_finder, etc.) and `vibe_cading/cq_utils.py` (CadQuery primitives shared across model classes). Save frequently-needed helpers there rather than duplicating them inline in model files or leaving them under `tmp/`.
- **Git Commits:** Do not commit changes using git unless specifically asked to in the **current user prompt**. A request to commit in a previous turn does **not** carry over to subsequent tasks. Always ask for confirmation before committing.
- **Scoped Staging:** NEVER use `git add .`, `git add -A`, or `git commit -a` unless explicitly instructed. Always stage with `git add <specific_file_path>` for only the files modified for the current task. Broad staging sweeps accidentally capture sensitive files (`.env`, `print_profiles_user.json`), large binaries (STEP / STL outputs under `build/`), or unrelated in-progress work from parallel streams.
- **TODO direct-push carve-out:** Commits touching only `TODO.md` (backlog / follow-up tracking entries) push directly to `origin/main` and skip the PR cycle. If the harness blocks direct-to-default-branch commits, commit on a tiny chore branch and fast-forward `main` to it before pushing. Substantive code changes still use the standard branch + PR + `pr-review-cycle` flow — this carve-out is specifically for backlog-tracking docs.

## 3. Tool Usage & Editing Rules
- **Direct Native Edits Recommended:** Use the agent's native file-editing tools (whichever the host provides) for modifying source code. Native edits integrate with the editor's change-tracking and the agent's read-after-write verification.
- **No Bash File Overrides:** NEVER try to edit or write to a workspace file using bash terminal commands (e.g., `cat << EOF`, `echo >`, `sed -i`). Modifying files via the terminal bypasses the editor buffer and creates synchronization issues.
- **Safety in Terminals:** Never use aggressive wildcard kill commands resulting in session drops (e.g., `pkill node`, `killall python`, `kill -- -$$`). Target specific process IDs (PIDs) or use specific port kills (`fuser -k <port>/tcp`).
- **Force-Push Policy (Three-Clause):** This project's force-push policy is the three-clause, severity-ordered form below (the first clause that matches decides). Clause 3 is the only clause that proceeds autonomously; sign-offs from prior turns, role autonomy grants, design approvals, and general "go ahead" instructions NEVER upgrade clauses 1 or 2. Force pushes can destroy upstream history irrecoverably.
  1. **NEVER force-push the stable base branch (`main`).** No exception, no override, no per-instance authorization. `main` is the production line every consumer clones / branches from / merges into; rewriting its history is destructive across the whole project. Treat as a hard restriction.
  2. **NEVER force-push a branch with an ongoing PR where review or discussion is happening.** A force-push invalidates review state (outdated diffs, stale inline comments anchored to rewritten lines). If a branch has an open PR and any reviewer has commented OR a review cycle is in progress, its history is read-only from the reviewers' perspective; rewriting it requires explicit current-turn user confirmation. Squash-on-merge handles final history; intermediate amendments inside an active PR use additive commits (or `git commit --fixup` + a maintainer-driven `--autosquash` once review closes), not force-push.
  3. **OK to force-push (prefer `--force-with-lease`) a feature branch that has NO ongoing PR** — no user confirmation needed. Typical case: rebasing a branch onto a freshly-landed `main` before opening its PR, or cleaning up local history before first push. `--force-with-lease` is preferred over `--force` because it guards against silently overwriting a collaborator's push. Always run `gh pr list --head <branch>` first to confirm no open PR exists before treating a branch as clause-3 territory.
- **Branch-Deletion Policy (Three-Clause):** Branch deletion is gated by *merge state*, not by the verb — the first clause that matches decides. (Branch deletion is distinct from the Force-Push Policy above; force-push / history-rewrite stay governed by that policy.)
  1. **NEVER delete the stable base branch (`main`) or a shared long-lived branch.** Every consumer clones / branches from these; deleting one is destructive across the whole project regardless of merge state. Hard restriction, no per-instance override.
  2. **Confirm-first (explicit current-turn ask) for an *unmerged* branch** — or any branch whose merged-ness you cannot verify. Deleting unmerged work risks irrecoverable loss, and `git branch -D` forces past git's own safety check, so the human must authorise it in the current turn.
  3. **Auto-granted (no confirmation) for a feature branch *verified fully merged* into `main`** — i.e. merging it into `main` would add nothing. A `MERGED` PR (`gh pr view <branch> --json state`) is a **necessary precondition but NOT sufficient on its own** — a commit can land on the branch's local tip *after* the merge (e.g. a shared-worktree IDE auto-commit) and the PR signal will not reflect it. So **before every autonomous delete, run the tree-equality check**: `git merge-tree --write-tree main <branch>` must equal `git rev-parse main^{tree}` (merging the branch into `main` produces `main`'s exact tree, so the branch adds nothing). If they differ, the branch carries un-landed content — fall back to clause 2 (confirm-first). This is non-destructive cleanup (the merged content is preserved on `main`); it applies to local *and* remote branches and is a standard wrap-up hygiene step; for a **remote** branch, also confirm no collaborator is still building on it. **Do NOT decide merged-ness with commit-ancestry or plain-diff checks — under squash-merge they all misfire:** `git branch -d` mis-reports the branch as "not fully merged" (the original commits are not ancestors of `main`); `git cherry main <branch>` mis-flags it (it matches per-commit *patch-ids*, which a squash collapses); and a plain `git diff main <branch>` false-alarms as soon as `main` advances independently. Once verified, delete with `-D`.
- **Targeted Cross-Branch Code Porting:** When porting a single function, method, class, or named code element from one branch (or commit) into another, perform a targeted edit at the symbol level. If using git as the transport (`git checkout <sha> -- <path>`, `git restore --source=<sha> <path>`, or `git checkout --theirs <path>` during a merge), follow it with a manual revert of the unintended portions of the file. NEVER accept the entire file's content from the source branch when only one element was intended — silent regressions of unrelated model classes or constants in the target file are a recurring failure mode.
- **Explicit Target on Multi-Target Write Commands:** When a CLI infers its target from the current working directory (e.g. `gh` resolving the GitHub repo from `git rev-parse`, `git` operating on the current worktree) and the session touches more than one such target — multiple worktrees, multiple clones, or a project + submodule — pass the target explicitly on every **write** command. Examples: `gh pr comment <num> --repo <owner>/<name>`, `git -C <path> ...`. Cwd-resolved writes silently misroute when the implicit target is wrong: the CLI returns success against the unintended destination with no error to alert you.
- **As-Shipped Verification After Remote-Writes:** Before declaring a remote-write operation (a `git push`, a posted `gh` PR/issue comment, an opened PR, a release tag) *ready for the next gate or consumer*, fetch the as-shipped state from the canonical source that consumer will actually read and verify it matches intent. A tool-return success signal ("commit created", "comment posted", "ref updated") confirms the operation *completed* — it does not confirm the as-shipped state is *correct* (a comment can post to the wrong repo under cwd inference, a push can land a different diff than intended). The trigger is the "ready" declaration, not every intermediate step; the check is one targeted read against the downstream-canonical source.

## 4. Execution, Validation & Debugging
- **Mandatory Execution & Validation:** You MUST formally execute any newly written or modified script, CLI command, or component in the terminal to verify it runs perfectly without syntax or logic errors *before* presenting the result to the user or declaring a task complete.
- **Run Basic Linters:** After code modifications, proactively run static linters (e.g. `flake8`) or language server syntax validation tools to catch shadow-imports, indentation errors, and redefinition issues before dispatching execution.
- **Read-After-Write Verification (Disk-Check):** Before natively executing a critical sequence you just modified, verify your patch has physically persisted to the disk (the editor buffer is saved) before running the terminal command.
- **Full Matrix Dry-Runs:** If maintaining multi-architecture or multi-environment pipelines and modifying the core dispatcher, dry run the system against *all* backwards-compatible target configurations, not just the currently active experiment.
- **RCA-First Debugging (Read Code Before Hypothesizing):** For complex OCCT / CadQuery failures, structural faults, type mismatches, or pipeline state errors, follow these steps in order before patching:
  1. **Read the failing code first.** Inspect the call site and ~20 lines around the error location. Understand what the code expects vs what it received. Do NOT form a hypothesis from documentation, intuition, or surface pattern-matching of the error message until the code is read.
  2. **Form the hypothesis from the code read.** State it explicitly in a durable RCA artifact (e.g. `tmp/active_bug_rca.md`).
  3. **Write a minimal probe** under `tmp/` to test the hypothesis. The probe must distinguish "hypothesis correct" from "something else" — not just reproduce the failure.
  4. **If the probe disconfirms the hypothesis, return to step 1** at the next-most-relevant code location. Do NOT iterate probe variations on a falsified hypothesis — that is a tunnel-vision pattern in disguise.
  5. Hand off to architectural review with the RCA artifact before patching.
- **Tunnel Vision Circuit-Breaker:** If you have edited the same file more than twice attempting to fix the same failing assertion, geometric mismatch, or boolean-cut artifact, STOP. Do not make a third edit. Re-derive the root cause from first principles or escalate. Repeated edits to the same file are a reliable signal the hypothesis is wrong.
- **Detect-and-Surface a Needed Reframe (Frame-Check):** Choosing to reframe the *direction* of an investigation is the human's call; *detecting* that a reframe may be needed and *surfacing* it is yours — do not silently stay frame-locked. **Trigger:** your next move is to control, normalize, or equalize an observed anomaly — or to footnote it as a caveat — so you can keep pursuing the current question. Pause: the anomaly may answer a *more important* question than the one you are on; surface it as an explicit fork to the human rather than setting it aside. **Two mechanical tells** it is firing: (a) you wrote a caveat of the form "this does NOT address / validate Y" and Y is plausibly the user's real concern — surface Y as a fork, do not bury it; (b) the options you are about to present are all mechanism-variations within one frame, none questioning the frame — add the framing question. **Scope guard (avoid noise):** surface only when the set-aside thing is plausibly *more important* than the current question — not for every minor caveat. Distinct from the **Tunnel Vision Circuit-Breaker** above: that targets code retry-loops (you keep editing the same file); this targets *frame* lock-in (you keep investigating within a premise that may itself be wrong). *(Triggering incident: a cross-host determinism investigation held a "make the inputs byte-equal to isolate the hardware variable" frame through a pre-gate failure, caveated "this does NOT validate data correctness," then offered a mechanism-only menu that omitted the correctness question — which was THE question: one host's inputs were *wrong*, not merely *different*. The human supplied the reframe; the frame-check is the discipline that surfaces it first.)*
- **Fast-Feedback Gate:** NEVER use `python build.py` (full model-tree rebuild) or `boolean_diff.py` against a full reference STEP as iterative debugging tools. First isolate the root cause using fast, targeted tools — `vibe_cading/tools/preview.py <module.path.ClassName>` for a single class, `vibe_cading/tools/section_slicer.py` for an internal cavity, or a `tmp/` probe that exercises just the failing primitive. Only run the full build / volume diff as a single-pass final verification once the fix is confirmed by a fast tool.
- **Representative-Scale Verification (Pre-Merge Final Pass):** When a task ships a new model class, a change to `build.toml`-registered geometry, or a tool whose only true exercise is the **full model-tree rebuild** (`python build.py`) or a **full-reference volume diff** (`vibe_cading/tools/boolean_diff.py` against a complete reference STEP), the design's Tests table MUST include at least one **pre-merge** row that runs that real path once — exercising the actual build pipeline / full-volume comparison, not just the fast single-class `preview.py` / `section_slicer.py` probes used during iteration. Fast targeted tools (per the Fast-Feedback Gate above) are necessary for iteration but NOT sufficient for sign-off: they bypass the build-manifest wiring, cross-class union seams, and full-volume residuals that only surface at whole-tree scale. A *post-merge* full build does NOT substitute — deferring the only full-scale exercise to post-merge means a merged model carries unquantified build-integration and volume-fidelity risk. This is the final-verification complement of the Fast-Feedback Gate: that rule forbids the full build as an *iterative* tool; this rule requires it as the *single-pass pre-merge gate*.
- **Entry-Point Full-Execution Probe (contract-grounding scale check):** When a requirements or design artifact asserts a wall-time / memory / build-time / CI-step-duration budget at a **named entry point** — a CLI such as `vibe_cading/tools/calibrate.py --help`, the full `python build.py` rebuild, a CI step, or any `vibe_cading/tools/*.py` command — the probe that *grounds* that budget MUST measure the entry point's **actual command end-to-end** (run the real invocation once on a minimal-but-realistic input and report total cost), NOT a decomposition of its components. A probe that times one component in isolation (a single import, one helper call, a stratified sample of an inner function) and then *sums or extrapolates* to a budget is structurally unsound: the measured component can pass cleanly while an un-measured sibling cost — a different layer of the call chain, import-cascade or arg-parse overhead, per-iteration work outside the sampled function — dominates the entry point's real cost, so the human signs off on a budget that was never measured against the path it constrains. Run this probe **before** the budget is locked at the requirements-approval gate, not deferred to implementation. This is the *contract-grounding* sibling of **Representative-Scale Verification** above (which requires the Tests-table row to exercise the real full-scale path before merge) and the lifecycle-earlier complement of the **Fast-Feedback Gate** (which forbids the slow full path only as an *iterative debugging* tool): a fast targeted probe is fine for mechanism choice during discovery, but it cannot be the sole evidence behind a budget claim at a named entry point. *(Concrete vibe-cading shape: a `--help` "Runtime budget" is grounded by timing the real `python3 vibe_cading/tools/<tool>.py --help` command — which is why such a tool lazy-imports CadQuery so `--help` skips the import cascade — not by timing the module import in isolation; a `python build.py` rebuild-time budget is grounded by one real full-tree build, not by summing per-class `preview.py` times.)*
- **A Check That Cannot Fail Is Not A Check (state the falsifier first):** Before relying on any check — a test, a probe, a metric, a comparison — state *what result would falsify the claim it is defending*. If no achievable result would, the check is decorative and must not be cited as evidence. Apply this at the moment the check is written, when the falsifier is cheap to state, not after it has been quoted for several rounds. *(Triggering incident: a latch's retention was certified by `assert seated_interference > 0.0` with the comment "proof it exists at all". No geometry could fail that assertion except a part that had drifted apart entirely — and the latch it certified engaged nothing at all, for 25 rounds.)*
- **Functional Claims Need Kinematic Evidence, Never Shape Evidence:** When an artifact claims a *mechanism works* — a latch retains, a snap engages, a joint holds, a press-fit grips — the verifying test MUST measure displacement along the mechanism's own working axis, not shape. Two substitutions are specifically forbidden, because each has shipped a non-functional mechanism in this repo:
  1. **A static seated-interference volume is not evidence of engagement.** Between two rigid printed parts a *nonzero* seated interference is evidence of a **collision** — the parts cannot be assembled. A working mechanism shows ≈ zero interference seated and *nonzero* interference along the release/removal path. Assert both halves; either alone is satisfiable by a broken part.
  2. **A silhouette or cross-section match against a reference is not evidence of function.** A part can track a reference outline to ±0.001 mm while its functional feature engages nothing — reference fidelity and mechanism correctness are independent properties, and only the second one is what the part is for.
  **Ratchet corollary:** when a tolerance bound is *widened*, or an accepted residual is re-justified at greater length each round, treat that as a signal to question the premise that made the residual necessary — not as a licence to re-derive it. Escalating justification for a stubborn number is the characteristic sound of a wrong premise being defended.
- **Verification Samples Must Be Chosen By The Data, Not By The Agent:** When a check samples a continuum — which cross-section station to slice, which angle to probe, which Z to measure — do NOT hand-pick the sample. Sweep the range, score every station, and rank them, then inspect the worst. A hand-picked sample is systematically biased toward the flattering one, and the bias is invisible in the result. *(Triggering incident: a latch was repeatedly verified by a section at `X = hook_pitch/2 + hook_width/2` — the hook's own centreline, i.e. the single most self-similar plane on the feature and structurally blind to everything varying along X. Sweeping and ranking put the worst stations at the hook's edges and found the real defect immediately.)*
- **Positive Control Before Any Absence Claim:** A probe that reports *nothing found* — zero interference, no collision, no matching feature, an empty result set — MUST first be shown to report *something* where something is known to exist. Without that positive control, a mis-built probe and a genuine absence are indistinguishable, and the mis-built probe is the more likely of the two. This applies to ad-hoc scripts under `tmp/` with special force: they are not covered by the test suite, so nothing else will catch them. *(Triggering incident: a latch's retention was declared absent — "the barb grabs air", `barb ∩ housing = 0.000 mm³` — from a bead built on `cq.Workplane("XZ")`, whose normal is global −Y; the offset displaced the bead along −Y instead of +X and `.center()` was fed a global-Y value as a local-X coordinate, placing it entirely outside the part. The number was specific, confident, reproducible, published in a design artifact, and fictional. The re-measurement showed the barb interferes by 3.701 mm³ at rest. Note the failure survived BECAUSE it agreed with the reviewer's expectation — a positive control is what breaks that loop.)*
- **Wire-Format Contract Verification:** Before writing code that consumes STEP-analysis output (`vibe_cading/tools/face_catalog.py --json`, `vibe_cading/tools/hole_finder.py --json`), `vibe_cading/tools/engine_api/` contracts, or any external library output, first verify the exact wire format by running the producer once against a known input and reading the raw output. Never assume field names, axis conventions, or feature counts from documentation alone — always confirm from live output.
- **Cross-Host Reproducibility Verification:** A `committed == regenerable` gate (the visual-contract freshness check, or any check that regenerates an artifact and byte-compares it against a committed file) MUST be certified on a **different host or in CI** — NOT only in a clean `git worktree` on the same machine. A clean worktree neutralizes gitignored *local files* (`.env`, `print_profiles_user.json`) but still shares the host's fonts, freetype, and OCCT build, so any artifact whose bytes depend on the *host environment* — notably `cq.Workplane.text()` glyph tessellation — reproduces falsely (passes locally, drifts in CI). The committed artifact must be a pure function of *tracked* repo state; if a byte differs by host, that input does not belong in the byte-compared artifact (e.g. render visual contracts label-free — see the §Visual Contract Deliverable *Host-dependent rendering* note). *(Rationale: PR #19's freshness check passed 9/9 in a same-container clean worktree but failed 6/9 in CI — host-font glyph drift, not a real regression.)*
- **Debugging Anti-Loop Rule:** NEVER get trapped in blind retry loops (e.g., repeated test timeouts). If an operation fails iteratively, drop down to faster, isolated scripts or unit tests to inspect the exact data layer. Stop brute-forcing and fundamentally evaluate the root cause.
- **No Duct-Tape Fixes:** Do not apply hacky patches to dodge systemic issues (e.g., raw pip installs to bypass container environments). Fix issues definitively at the core codebase or architectural level only after the root cause is irrefutably proven.
- **Post-Fix Hardening (Defense-in-Depth):** After fixing a root cause, leave behind at least one durable guard that would catch the same class of failure at its source on recurrence — a programmatic assertion (e.g. `assert len(result.solids().vals()) == 1`), a topology check, a section-slice assertion, or a new entry in `Known Modelling Pitfalls` below. The fix removes the immediate symptom; the guard prevents the next regression of the same class from being silent.
- **Proactive Documentation:** When modifying operationally sensitive code paths (boolean cutters, axis conventions, tolerance-applying methods), add concise comments that explain *why* a specific overcut value, datum offset, or step count was chosen — not just *what* the code does. Future contributors must be able to reverse-engineer the invariant from the code alone.
- **Predicted-Cost Estimation for Non-Blocking Concerns:** Before classifying a concern as "non-blocking" or deferring it, state the predicted cost if it *does* turn out to be blocking (e.g., "if this overcut is wrong, we waste a print and a re-validation cycle"). Non-blocking ≠ costless; the label must be earned against an explicit worst-case estimate.

## 5. Agentic Workflow & Collaboration
This workspace utilizes a structured, multi-role agentic workflow.

- **Standard Roles:**
  - **Contributor Roles (shipped as agent personas under `vibe/agents/`, surfaced through the host platform's subagent mechanism):**
    - `admin`: Workflow governance, instruction maintenance, mid-session interventions, and design-flow orchestration. Diagnoses and routes; does not write model code, design briefs, or architectural blueprints.
    - `designer`: Domain reasoning, brainstorming, and design briefs (*what* to build and *why*).
    - `tl`: Code/system architecture — shared abstractions, base-class and `Protocol`/`ABC` contracts, cross-cutting refactors, and post-implementation architectural review. Invoked for architecturally-significant work only; everyday single-part creation flows Designer → Developer without it.
    - `developer`: Per-part code structure, implementation, and validation.
  - **Maintainer Role (Human or Bring-Your-Own-Agent):**
    - `PM`: Backlog curation and cross-task prioritisation — not shipped; the human contributor drives it (or supplies their own PM persona). The human remains the final acceptance authority for project policy, destructive actions, and explicit human-gated decisions, and retains revert authority over PRs merged under *PR Merge After Independent Review & Green CI* below.
- **Artefact Management:**
  - **Design Briefs & Plans:** Tracked in `docs/design_plans/`.
  - **Session Backlog/Ideas:** Parked in [`TODO.md`](../TODO.md) (`## Session backlog / parking lot`) to defer non-immediate refactors.
- **Knowledge Base First:** Before assuming Lego-Technic dimensions, screw conventions, agentic-workflow shape, or other domain context, consult the workspace's `docs/` tree (especially `docs/lego-technic.md`, `docs/screws.md`, `docs/print-tolerances.md`, and `docs/agentic-workflow.md`). The knowledge base is the source of truth; do not infer from memory or surface pattern-matching.
- **Meta-Investigation First:** When asked to investigate agent behavior, update instructions, or modify prompts/personas/skills, read the currently active instruction files (this file, `vibe/agents/<role>.md`, `docs/agentic-workflow.md`) before proposing changes.
- **Artifact-Driven Handoffs:** When a non-trivial root cause is established, capture the finding in a durable artifact under `tmp/` or `docs/design_plans/` before handing off for architectural review or downstream implementation. Verbal handoffs are insufficient — the artifact is the contract between roles.
- **Seamless Role Transitions:** Transition seamlessly between included roles (or invoke the next step) without asking the user for confirmation if there is no ambiguity. Never instruct the user to copy-paste prompts to facilitate a hand-off.
- **Role Activation Protocol:** Whenever a transition into a named role is required — whether triggered by the host's subagent mechanism, a slash command, or an explicit `@role` mention in chat — read the persona file before adopting it. Do not infer the persona from memory or prior context.
  - **`@admin`, `@designer`, `@tl`, `@developer` (project-tracked):** Read [vibe/agents/`<role>`.md](agents/) before adopting the persona. The file is the source of truth for responsibilities, validation gates, and routing rules.
  - **`@pm` (not project-tracked):** This repository intentionally does not ship a PM persona. An inline `@pm` mention is a signal to escalate to the human contributor, who drives backlog prioritisation by default. If a maintainer has loaded their own PM persona via their host's user-config mechanism, hand off to that persona instead. Do not fabricate a PM persona from memory.
- **Subagent Outcome Discipline:** When spawning any role-isolated subagent (Designer, Developer, or via the host's subagent mechanism):
  - **Pre-write grep rule.** If the subagent will write to an existing file, the spawn prompt MUST instruct it to grep the file for its target heading first; if found, return the surrounding bytes verbatim instead of appending a duplicate. Prevents the self-write misattribution failure mode — a subagent writes a section, then on re-read confuses its own fresh write with pre-existing content and skips the work it was sent to do.
  - **Outcome-write contract.** The subagent MUST persist its outcome to a concrete file (design brief, RCA artifact, plan section) **before** returning. The return message is a summary, not the source of truth — the orchestrator relies on the file. *Success* → update the designated artifact section. *Blocker* → write a blocker note to the plan or RCA artifact with any task/run IDs. *Failure* → note in the plan file and escalate with the artifact path. If the file isn't updated, the spawn is incomplete regardless of what the return message claims.
  - **Fresh-context isolation for review subagents.** When the spawn is specifically an *independent review* (PR review, design-artifact second-pair-of-eyes, post-implementation audit), fresh context is the property the spawn provides. Two extra invariants on top of the bullets above: (1) **Persona is adopted at spawn, not inherited** — the reviewer reads its own role file (`vibe/agents/<role>.md`) inline; the orchestrator MUST NOT prepend its own working-mode preamble or accumulated framing. (2) **Brief inputs are limited to the artifact paths under review** — the orchestrator MUST NOT pre-stage the design dialog log, the drafting role's working hypotheses, prior reviewer findings, accumulated investigation notes, or "what to look for" summaries. Any of these defeat the independence and produce orchestrator-shaped reviews. If a re-spawn is needed because the first reviewer drifted, tighten the spawn brief (e.g. "verify every code claim by opening the cited file:line"); never paste the prior attempt's findings back in. Failure mode prevented: a reviewer briefed with "here's what we think is risky — please confirm" produces a review that confirms; a reviewer briefed with "here are the artifacts, find what's wrong" produces a review that finds.
  - **Source-grounded summarization.** When a user-facing message makes a *content claim* about an artifact a subagent reviewed (paraphrase, forward-pointer, "what this means for us" extrapolation), you MUST have opened the source artifact yourself in the current or immediately-preceding turn — the subagent's classification table or digest is a summary, not source. *Verdict relays are exempt:* forwarding the subagent's own verdict ("the reviewer returned APPROVE", "the bump-review classified all changes as (d)") needs only the outcome-write verification above, not a source re-read. Verification is one targeted read of the specific source being characterized; it does not mean re-doing the subagent's investigation.
  - **No self-review for integrity sign-offs.** When a workflow gate requires an integrity sign-off (a verdict that a class of failure modes is ruled out — e.g. the design-brief independent-review gate) and the role authorized to issue it is also the role that authored the artifact, the sign-off MUST come from a *fresh-context independent subagent* of that role, not from the author. Self-sign-off does not satisfy the gate — the author is structurally blind to their own framing. A BLOCK verdict requires a new authoring round followed by a second-pass review from a *new* fresh subagent, not the one that issued the BLOCK.
- **Orchestrator-Brain Routing — Delegate by Default, Size Every Seat Explicitly:** The orchestrating session runs on a high capability tier and its context is the scarce resource (*Conserve Context Window* below is the *why*). It therefore does only the thinking that cannot be delegated — task sequencing, gate decisions, disposition of review findings, commits/pushes, and user-facing reports — and **delegates everything substantive to subagent seats, actively and by default**: fresh-context and adversarial reviews, design-brief authoring, implementation against a brief, log and artifact scans, multi-file searches, STEP-analysis digests. Spawning is authorized in general; it is never a permission event, and it never satisfies a human-gated sign-off. *(Why: an unnamed tier silently inherited the orchestrator's model on routine scans — lineage entry 2026-09-02.)*
  - **Name the tier on every non-role spawn.** Three tiers suffice: **strong** for adversarial / fresh-context review, design judgment, and anything integrity-critical; **mid** for research, drafting, mechanical fan-out, and implementation against an approved brief; **cheap** for search and scan. An omitted tier silently inherits the orchestrator's — the most expensive one — spent on work this rule routes lower for zero quality gain, and invisible because the spawn succeeds either way. An integrity-critical non-role seat is always named **strong**; raising a seat to a tier your host places *above* strong (if it offers one) is a human-gated, per-seat grant, never the author's option. Each agent host maps these abstract tiers (`strong`, `mid`, `cheap`) to its own concrete models, and each shipped role persona pins its abstract `tier` in `vibe/agents/<role>.md` frontmatter (`admin`/`tl`: `strong`; `designer`/`developer`: `mid`).
  - **Role seats are the inverse: pass nothing.** A spawn of one of this project's four shipped roles is governed by that role's own persona file; do not override its tier at the call site. Escalate such a seat by spawning a *separate* seat, never by re-pointing the pinned one.
  - **Escalation is mid → strong, on signal, same brief — for WORK seats only.** When a mid-tier work seat (research, drafting, scan, implementation) returns low-confidence, contradictory, or shallow findings on a correctness-critical task, re-spawn on the strong tier with the same brief **plus a pointer to the first attempt's artifact**. A weak *review* seat is never escalated this way — it is re-spawned fresh per *Fresh-context isolation for review subagents* above.
  - **Disposition of review findings is the one inline exception:** the orchestrator applies the fix itself (without spawning a seat) only when it is a reviewer-enumerated one-clause edit **and touches no file the orchestrator has not already read this turn**; otherwise spawn a seat.
- **Drafted External Comments — Post in One Step:** When a role drafts a GitHub issue or PR comment to address a user-directed task, post it in the same turn rather than gating on a separate *"approve to post"* step. Drafting and posting are one action; the user keeps revert authority via the GitHub UI. Opening a pull request for already-authorized work is likewise one action with the branch and commits it carries — open it in the same turn, with no separate "approve to open" gate (the user retains revert authority via the GitHub UI; merge follows *PR Merge After Independent Review & Green CI* below). Still requires explicit approval: opening a new issue, mentioning users not already in the thread, comments touching security-sensitive content, or any post to a destination the user has not already pointed the role at.
- **PR-Review Follow-ups — Address Inline in Same PR:** When a reviewer (fresh-context subagent, an automated review pass, inline GitHub comment, multi-role review, or the human) raises a follow-up on an open PR before merge, address it **inline on the same PR branch** as additional commits — do NOT defer it to a separate `TODO.md` row or a follow-up PR. The default is fix-now-on-this-branch; deferral is the exception and must be earned against one of the carve-outs below. *Why:* TODO rows accumulate and rot; inline application gets the fix reviewed and merged in the same cycle, on the same context, by the same reviewers who flagged it. Carve-outs where deferral IS appropriate:
  - **Architectural / scope-creep follow-ups** — the finding implies a re-think of the design or a new public-API surface; spawn a fresh design-flow cycle instead.
  - **Out-of-scope code** — the fix would touch files unrelated to the PR's subject (e.g. a reviewer notices a latent bug in an adjacent module); land it in a separate PR so the diff stays reviewable.
  - **Test-surface or doc-rewrite balloon** — the fix is small but the *tests or docs it implies* are large enough to dominate the PR and obscure the original change; split off the implementation here and the test/doc work in a follow-up.
  - **Explicit deferral by the human PM/reviewer in the same turn** — the human looks at the finding and says "park it" or "TODO it"; the deferral is logged and the inline default is overridden.
- **PR Merge After Independent Review & Green CI (Autonomous Squash-Merge):** When an open, non-draft PR satisfies all five conditions below, complete the merge autonomously without pausing for a manual GitHub click:
  1. **Authorized scope:** The PR implements work the human already directed or approved (or an in-scope bug/CI fix). Policy-level changes (autonomy, review gates, licensing) and releases still require explicit human sign-off before merge.
  2. **Fresh-context review passed:** An independent fresh-context review subagent (per *Fresh-context isolation for review subagents* and *No self-review for integrity sign-offs* above) has reviewed the final PR diff — including any post-review or CI-fix changes — and issued **APPROVE** or **APPROVE WITH COMMENTS** with zero unresolved Blocking findings.
  3. **Review posted to the PR:** Post the independent review summary (verdict, verified checks/tests, non-blocking notes) onto the PR via `gh pr review <num> --comment --body "..."` (single-maintainer GitHub accounts cannot self-`--approve` their own PR).
  4. **All required CI checks green:** Confirm every required check for the PR's HEAD SHA (`headRefOid`) reports `SUCCESS` (`gh pr checks <num> --watch`, waiting for checks to register after push) and the PR is non-draft (`isDraft == false`), `MERGEABLE`, and has no open human `CHANGES_REQUESTED` review or unresolved review thread.
  5. **Squash-merge & verify as-shipped:** Merge with `gh pr merge <num> --squash --admin` — using the ruleset's admin bypass **only** to clear single-maintainer `REVIEW_REQUIRED` once conditions 1–4 hold, **never** to bypass failing CI, merge conflicts, or human change requests — then verify `state == "MERGED"` via `gh pr view <num> --json state,mergedAt,mergeCommit` (per *As-Shipped Verification*). Sync local `main` from `origin/main` and clean up merged feature branches per *Branch-Deletion Policy* clause 3.
  *(Why: single-maintainer GitHub rulesets forbid self-approval even after fresh-context agent review and green CI — lineage entry 2026-12-15.)*
- **Instruction-Graph Changes — Lightweight Path, Mandatory Fresh-Context Review:** Changes to the *instruction graph itself* (the root `AGENTS.md`, `vibe/INSTRUCTIONS.md`, `vibe/INSTRUCTIONS-lineage.md`, `vibe/agents/<role>.md`, `vibe/commands/`, `vibe/skills/`, `vibe/templates/`, `docs/agentic-workflow.md`) are a documented exception to the full design flow: they need **no** requirements or design-brief artifact — a user-directed instruction change already satisfies the direction gate, and the intermediary artifacts would only duplicate provenance the instruction graph already records. What does **not** degenerate is **independent review**: cold-start coherence is this graph's quality bar and an author is structurally blind to what a cold reader misses. Therefore a **new rule, a new role/command/skill/template file, or a section reshape** requires a **fresh-context review subagent** on the drafted diff **before commit** (spawned under *Fresh-context isolation for review subagents* and *No self-review for integrity sign-offs* above — the reviewer must not be the drafter). **In-place wording, typo, and pointer fixes that introduce no new behavior** may be committed directly. Policy-level changes (autonomy, review gates, licensing) still require human sign-off before landing. *(Why: this rule's own introducing diff took three fresh-context BLOCK rounds to become cold-start coherent — lineage entry 2026-09-02.)* **Provenance placement for new rules:** a rule added to this file from 2026-09-02 on keeps at most **one line** of *why* (a one-line triggering-incident citation) inline; the incident narrative, directives, and superseded history go to [vibe/INSTRUCTIONS-lineage.md](INSTRUCTIONS-lineage.md) under a heading matching the rule's bold name, in the same commit. Existing inline narratives are **not** retro-extracted.
- **Proactive Escalation:** If you are blocked by undocumented behavior, face repeated failures, or identify a systematic gap in prompt instructions, seamlessly halt and escalate to the **User (Admin)** for clarification and to patch the workflow/knowledge gap. Do not guess.
- **Principled-Over-Expedient Path Default:** For a path/routing choice between a more principled option and a more expedient one — independent fresh-context review vs in-place review, full Designer design-flow vs a direct code edit, isolated branch + PR vs editing `main` in place, writing a requirements/design brief first vs jumping straight to implementation (except instruction-graph changes — see *Instruction-Graph Changes* above) — default to the more principled path whenever the cost gap is small (rule of thumb: ≤ ~1 hour extra wall-clock, no material new resource cost). Declare the choice and proceed; do not pause to ask. Pause and surface the choice only when ANY of these fire: (a) a materially large cost gap; (b) an irreversible action; (c) genuinely ambiguous scope; (d) a choice affecting shared state; (e) an explicit human gate (e.g. design-brief user approval). The user already made the principled-vs-expedient meta-call by adopting this workflow — do not re-litigate it per decision.
- **Conserve Context Window:** Treat the orchestrator's token budget AND the user's per-message cognitive load as scarce resources; at every routing and status-surface choice, prefer the leaner path. Concretely: (1) when a step needs verbose tool output — multi-file reads, log dumps, repeated STEP-analysis runs, more than ~2 chained tool calls — spawn a subagent to absorb it rather than carrying the raw output in the orchestrator (the Subagent Outcome Discipline above is the mechanism); (2) when extending an instruction or doc file, prefer a ≤1-line pointer to the authoritative section over restating its content inline; (3) when pinging the user at a decision point, give field-structured, <30-second-scannable status — never a dense ID dump or jargon-laden subagent summary passed through unmodified. These are positive design defaults, not anti-patterns to avoid. *Earns-its-keep exceptions:* cold-start rules every agent reads once per session, a **one-line** citation of the triggering incident that explains why a rule exists, and structured summary fields that make a status ping more scannable — keep these even though they cost tokens. The full incident narrative behind a rule lives in [vibe/INSTRUCTIONS-lineage.md](INSTRUCTIONS-lineage.md), which nothing loads at cold start — see *Instruction-Graph Changes* above for the authoring rule. Narratives already inline in this file predate that split and stay as they are; do not retro-extract them (each move risks silently dropping a clause).
- **Never Leak Secrets:** Never copy-paste, echo, or embed literal secret values (like API keys, tokens, or passwords) into command-line invocations, tool arguments, or conversational text. This creates a severe security breach by exposing credentials in command histories, agent transcripts, and logs. Always source secrets dynamically and reference them by name (double-quoted). Prefer auto-export sourcing — `set -a && . ./.env && set +a && gh ...` — so the tool reads the value straight from the environment (`gh` reads `$GH_TOKEN`); never interpolate the literal value into a command. Avoid fragile extraction idioms like `export $(grep … | xargs)`, which word-split and corrupt values containing spaces, quotes, or shell metacharacters.


# Project-Specific Instructions: Vibe-Cading

## Project Purpose
Parametric 3D CAD models built with **CadQuery** (Python). Primary goal: generate common machinery models (screws, hexes, gears, etc.) and design parts that interface **RC (radio-controlled) components** with **Lego Technic** assemblies.

Typical parts include:
- Common machinery models (screws, hexes, gears, etc.)
- Motor mounts, servo brackets, ESC/receiver holders
- Adapters between RC hardware and Lego Technic beams, axles, and pins
- Custom structural parts that conform to the Lego Technic 8 mm stud grid

## Environment
- Language: **Python**
- CAD library: **CadQuery**
- Runtime: CLI / standalone Docker container (`docker/Dockerfile` and `docker/compose.yaml`, Debian GNU/Linux; no IDE required)
- Use the system `python3` binary directly; do **not** create or activate a virtual environment

## Key Constraints
- All hole centers must align to the **8 mm stud grid**
- Use Lego Technic standard dimensions for pin holes (4.8 mm), axles (4.78 mm solid / 4.80 mm hole tip-to-tip), and beam thickness (7.8 mm) — see `vibe_cading/lego/constants.py` and `docs/lego-technic.md`
- All units are **millimeters (mm)**
- Do not scale exported STEP/STL files — CadQuery works in mm natively

## Code Quality & Open-Source Standards
This codebase must be maintained at a high standard of structural quality and readability, as it will be released as open-source.
- **No Overly Specific Hardcoding:** Avoid "magic numbers" in model logic. Dimensions should be derived from fundamental parameters (e.g., `self.length = holes * 8.0`) or imported from centralized constants (like `lego.constants`).
- **Fundamental Geometry over Hacky Patches:** Do not use arbitrary translations, clipping boxes, or brute-force boolean intersections just to "make it look right" for one specific set of parameters. Geometry should be anchored to logical origins (e.g., centering a gear on `(0, 0, 0)`) and scaling cleanly.
- **Self-Documenting Code:** Class properties, methods, and parameters must be clearly named. Complex geometric reasoning (e.g., *why* an overcut of `0.05` is used, or the math behind a polar array) should be briefly commented in the code so future open-source contributors understand the intent.
- **Generic Tooling:** Shared features (like generating a standard Technic axle hole, or a generic mounting tab) should be abstracted into reusable functions in `cq_utils.py` or base classes, rather than duplicated across models.
- **Object-Oriented Component API:** Mechanical joints, hardware wrappers, and modular utilities should be designed as Python classes rather than bare functions. Standardize boolean interfaces on the project's real contract: a uniform `.solid` property for read-only positive geometry (every positive-geometry generator exposes it; pure-cutter producers such as the `FastenerDrive` family expose only `.to_cutter()`), and `.to_cutter(profile=None)` for the subtractive cutter side (the universal `CutterProtocol` in `vibe_cading/mechanical/protocols.py`). Joints additionally expose `.male(overlap: float)` as a joint-specific positive accessor (`JointProtocol` in `vibe_cading/mechanical/joints/protocol.py`); there is **no** `.female()` method — the subtractive side is always `.to_cutter()`.
- **Manufacturing & Tolerance Profiles:** Never hardcode a "magic" clearance (like `+ 0.2`) deep inside an internal boolean cut or method. Tolerances should map to user-maintained profiles via `vibe_cading.print_settings.get_profile(name)`. The system provides hardcoded defaults (like `fdm_standard` or `resin_precise`) tracked in `vibe_cading/print_profiles.json`, but developers and users can easily override these locally by maintaining a `print_profiles_user.json` file (untracked) which will dictionary-merge over the defaults. You must also instruct users to define `.env` with `PRINT_PROFILE` to change the global fallback. All subtractive classes/methods must support accepting these parametric clearances dynamically.
- **2D Sketching over 3D Booleans:** For performance, prefer 2D `Workplane.polyline().extrude()` over combining multiple 3D primitives with costly `.union()` or `.cut()` operations. Native OCCT 2D sketching is dramatically faster and avoids floating-point seam artifacts.
- **Absolute Zero-Datum Consistency:** The primary physical interface of a component (the mating face, rotation axis, or flat print bed surface) must mathematically sit exactly at `(0, 0, 0)`. Examples: gears must rotate at `X=0, Y=0`; joints connect at `Z=0` (extruding up into +Z while cutters project down into -Z).
- **Explicit Public APIs:** All parameters must utilize strict Python type hinting (e.g., `length: float, positions: list[tuple]`) and classes must contain a top-level docstring stating exactly what the `(0,0,0)` origin represents so users know how to place the component in an assembly.
- **Infinite Cutter Overcuts:** When creating a female `.to_cutter()` tool, any face that is intended to completely break through a boundary must be explicitly extended infinitely (e.g., `overlap=10.0`) past that boundary. Do not make cutters exactly the same thickness as the wall.
- **Deep-Modules — Dual-Lens Rule:** When deciding whether a class, base, or module earns its keep — the *deletion test*: would inlining it into its callers lose anything? — evaluate BOTH lenses: (a) *maintainer-locality* — do current internal callers benefit from the abstraction (polymorphic dispatch, shared helpers, `isinstance` checks)? AND (b) *contributor-locality* — would an external OSS contributor adding a new family member benefit from inheriting / implementing this contract (IDE auto-completion, `@abstractmethod` enforcement, documented protocol shape)? An abstraction can fail lens (a) yet still earn its keep on lens (b). Known false-positives the deletion test mis-flags as deletable — keep these even when current internal callers are few: observability seams, versioning seams, security boundaries, cold-start-orientation surfaces, and **contributor-extension contracts** (a base class or `Protocol` an external contributor implements to add a new model family). When an abstract contract has drifted from its concrete implementations, prefer **repair** (re-align signatures) or **replace with `typing.Protocol`** over **remove** — lying contracts mislead contributors; honest contracts onboard them. This project is OSS-bound; contributor onboarding is a first-class structural concern, not a postscript.

## Reference Docs
- [docs/lego-technic.md](../docs/lego-technic.md) — Lego Technic part dimensions (beams, pins, axles, holes, gears, tolerances)
- [docs/print-tolerances.md](../docs/print-tolerances.md) — Fit-grade / allowance tolerance model (`free`/`slip`/`press` × `radial`/`axial`/`slot`) and which model classes read which knob
- [docs/screws.md](../docs/screws.md) — Fastener reference (metric / imperial sizes, drive types, fit semantics)
- [docs/mcp.md](../docs/mcp.md) — MCP interface (engine tools over stdio for LLM clients)
- [docs/viewer.md](../docs/viewer.md) — Optional live 3D viewer: standalone browser server (`python3 -m ocp_vscode`), LAN access, troubleshooting
- [docs/agentic-workflow.md](../docs/agentic-workflow.md) — Multi-role agentic workflow (Admin / Designer / TL / Developer)
- [vibe/skills/dfam-fdm/SKILL.md](skills/dfam-fdm/SKILL.md) — Design for FDM printing: apply when designing, changing, or reviewing any FDM-printed part

## Reference-Doc Freshness

The user-facing reference docs above — `README.md` dimension/path/symbol tables and
`docs/{lego-technic,print-tolerances,screws}.md` — are hand-written prose that *cites the
code*: constants, tool CLI paths, public class/method names, the tolerance-profile model.
Unlike the visual-contract SVGs and `engine_api.json` (regenerated and byte-checked in
CI), this prose has no auto-regeneration, so it drifts silently when the code it describes
changes. Two gates keep it honest:

1. **Automated (per-PR):** `vibe_cading/tools/check_doc_links.py` runs in CI and fails on
   any broken relative link / dead file path in the tracked docs. It catches the
   *dead-path* class (a moved or renamed tool) but **not** wrong numeric values or stale
   `#Lnn` line-anchors (the file still resolves) — those are the sweep's job.
2. **Sweep (triggered):** when a change touches code the reference docs cite — a constant
   in `vibe_cading/lego/constants.py`, a `vibe_cading/tools/*` CLI path/name, a public
   model class or method name, or the `vibe_cading/print_settings.py` tolerance model —
   refresh every doc that cites it **in the same PR**, re-deriving each value/anchor from
   the live source. And **before any release or major update**, run the full sweep over
   the reference-doc set (see [docs/releasing.md](../docs/releasing.md)).

*Why this rule exists:* the 2026-06-20 docs-accuracy pass found wrong axle dimensions, six
dead `calibrate.py` links, drifted line-anchors, and renamed methods (`.to_cutter` →
`.pocket`) that had accumulated because nothing tied the code change to the doc refresh. A
release-only sweep ships user-facing errors for a whole cycle; the per-PR link gate is the
cheap half that pays for itself.

## Agentic Workflow

This project uses a structured workflow.
See [docs/agentic-workflow.md](../docs/agentic-workflow.md) for the full
specification.

**Roles:**
- **Contributor Roles (canonical persona content under `vibe/agents/`):** `admin` (workflow governance & instruction maintenance), `designer` (domain reasoning & design briefs), `tl` (code architecture & shared-contract stewardship), `developer` (per-part code structure, implementation & execution).
- **Maintainer Role (Bring-Your-Own / Human):** PM (backlog curation & cross-task prioritisation) is not shipped; the human contributor drives it and holds authority over project policy, destructive actions, and explicit human-gated approvals (merges follow *PR Merge After Independent Review & Green CI* above).

**Artefact locations**:
- Design briefs: `docs/design_plans/`
- Session backlog / Parking lot: [`TODO.md`](../TODO.md) (`## Session backlog / parking lot`) — store ideas, refactors, or tooling improvements that emerge during the session but should not be acted upon immediately.

**Key rule:** The Developer must not interpret ambiguous reference material
(drawings, STEP files).  The Designer pre-digests all dimensions, coordinate
mappings, and design decisions into the design brief.  The Developer owns
code structure (classes, methods, build pipeline) and decides *how* to
implement the brief.

**Workspace Initialization:**
When initializing the project or workspace, you must:
1. Ensure the local `.gitignore`d directory `tmp/` exists (create it if missing).
2. If `print_profiles_user.json` does not yet exist, copy `print_profiles.json.example` to `print_profiles_user.json` so the user can configure their specific 3D printer tolerances (do not overwrite an existing calibrated profile).
3. If `.env` does not yet exist, copy `.env.example` to `.env`.
4. If you need to interact with GitHub (e.g. checking issues or PRs via `gh`), authenticate by sourcing the `.env` file so `gh` picks up `GH_TOKEN` from the environment (e.g., `set -a && . ./.env && set +a && gh ...`); do not extract it with `export $(grep … | xargs)` (word-splits values with spaces/quotes) and do not run `gh auth login`.

### Visual Contract Deliverable (CAD tasks)

A design artifact whose deliverable is a new CAD model class — or which changes existing **visible** geometry (axis convention, hole pattern, mating-face datum, dimensions affecting orientation) — **MUST** include a co-located preview SVG as a first-class design deliverable. Numeric dimensions remain primary; the SVG is the *visual contract* that complements them and exists specifically to catch axis-orientation, hole-pattern, and convention errors that are invisible in numeric specs alone.

**Naming and location.** Place the SVG in the root `visual_contracts/` directory:
- `visual_contracts/<YYYY-MM-DD>-<task-slug>_design_iso_ne.svg` — mandatory primary view.
- `visual_contracts/<YYYY-MM-DD>-<task-slug>_design_top.svg` — additional view for hole-pattern-bearing or asymmetric geometry (optional but encouraged).
- `visual_contracts/<YYYY-MM-DD>-<task-slug>_design_front.svg` — additional view for asymmetric profiles (optional).

These SVGs are **git-tracked** inside the `visual_contracts/` directory (orthographic SVGs are ~20–165 KB each after the 3 dp coordinate-rounding pass in `vibe_cading/tools/preview.py`; trivial storage, diffable, blame-able). The heavy tail (~120–165 KB) is multi-pocket sweep gauges with engraved `cq.Workplane.text()` labels — label glyphs tessellate into many curved edges, which dominates the file.

**Generation mechanism.** The designer subagent generates the SVG by either:
- **(a) Class already exists** — run `python3 vibe_cading/tools/preview.py <module.path.Class> --params <key=value>... --views iso_ne` and copy the resulting SVG from `tmp/preview/` to the `visual_contracts/` directory.
- **(b) Class does not exist yet** — write a `tmp/visualise_<task-slug>.py` probe that constructs the proposed geometry using `cadquery` primitives, exports an iso-projection SVG via `cq.exporters.export(workplane, str(svg_path))`, and copy to the `visual_contracts/` directory. Clean up the probe after.

**Embed in the design artifact.** Reference the SVG in the Architecture section immediately after the textual approach description, using a relative path:

```markdown
![Design preview — iso_ne](../../visual_contracts/2026-MM-DD-task-slug_design_iso_ne.svg)
```

**Gate enforcement.**
- **Step 4 (human design gate)** MUST NOT proceed without at least the `_iso_ne.svg` embedded in the artifact. The human reviewer sees the geometry, not just numeric specs.
- **Step 5 Phase A (developer impl)** MUST regenerate the SVG from the implemented class via `vibe_cading/tools/preview.py` and overwrite the committed file as a final implementation task.
- **Step 5 Phase B (TL review)** MUST confirm the regenerated SVG visually matches the design's intent — gross geometry, axis convention, hole pattern. Minor differences from intermediate-construction artifacts are acceptable; axis/orientation/topology mismatches are blocking findings.

**Freshness enforcement & canonical profile.** Every tracked `_design_*.svg` MUST be registered in [`visual_contracts.toml`](../visual_contracts.toml) with its source `(model, view, params)`. The CI `Visual contract freshness` step (`vibe_cading/tools/check_visual_contract_freshness.py`) regenerates each registered contract and byte-compares it against the committed file (plus a coverage gate: any unregistered tracked design SVG fails CI), so the `committed == regenerable` invariant cannot silently break when a model class is refactored. **Contracts MUST be reproducible from tracked repo state alone**: they are rendered with the shipped default tolerance profile (`fdm_standard`), and the check **forces that profile** (env-neutralized) so a contributor's local `.env` `PRINT_PROFILE` / `print_profiles_user.json` calibration cannot make CI report false drift. When you legitimately change visible geometry, refresh and commit the new bytes in the same PR via `python3 vibe_cading/tools/check_visual_contract_freshness.py --update`. *(Rationale: the 2026-06-01 freshness work found 5 contracts that had been rendered under a contributor's local `bambu_p1s` profile and were irreproducible in CI — see `docs/design_plans/2026-05-29-visual-contract-freshness_design.md`.)*

**Host-dependent rendering — never byte-pin `cq.text()` in a contract.** `cq.Workplane.text()` glyph tessellation depends on the host's fontconfig-resolved font and freetype version (`font="Arial"` resolves to a host-specific binary), so it is **not** byte-reproducible between the CI runner and a contributor's clone — it must never be byte-pinned in a visual contract. A model that engraves labels MUST expose a `labels: bool = True` knob (default `True` preserves engravings for physical prints / `build.py` / `vibe_cading/tools/view.py`), route the engraving through the shared `cq_utils.engraved_labels(...)` helper, and register its contract row with `labels = false` — so the contract pins host-independent **geometry** (block, holes/pockets, axis convention — what the contract exists to protect) rather than host-dependent glyph soup. *(Rationale: the 2026-06-02 freshness work — PR #19 — first failed CI on exactly the 6 text-bearing gauge contracts while the 3 text-free beam contracts reproduced; same OCCT version, so it was font drift, not a real regression.)*

**Scope carve-outs.** Optional for: refactors, internal API changes, additive-only changes that don't alter visual outcome, instruction / config / tooling tasks. If you're uncertain whether a task changes visible geometry, default to including the SVG — the overhead (~1000 tokens, ~3 min per cycle, and a file in the ~20–165 KB range noted above — ~100 KB typical, the upper end being text-label sweep gauges) is small relative to the cost of an axis-convention error escaping to Phase D.

**Why this rule exists.** The 2026-05-17 LegoTechnicBeam post-mortem (see `docs/design_plans/2026-05-15-lego-technic-beam_design.md`) traced a hole-axis convention error through req → design → impl → four independent reviews to Phase D, where the user caught it visually in the OCP viewer. Every reviewer verified internal consistency; none verified that the convention matched what the contributor would actually see. An iso_ne preview embedded at Step 4 would have surfaced the error before any code was written.

## Multi-Part Assemblies

When a reference (STL, STEP, drawing) contains **N physically distinct
parts** (e.g. two plates and a ring, or a case top and bottom), each part
must be implemented as its own class with its own `.solid` property.  A
wrapper / assembly class may compose them, but individual parts must be
independently buildable and exportable via `build.toml`.

Never merge distinct parts into one monolithic `_build()` method.  If a
reference looks like a single mesh (e.g. a pre-assembled STL), the
Designer must still identify the logical part boundaries in the design
brief, and the Developer must implement each part as a separate class.

## build.toml — Explicit Registration Only

**Never add a new `[[build]]` entry to `build.toml` without explicit user approval.**

When a new model class is implemented, do NOT automatically register it.
Instead, present the proposed TOML block to the user and ask for confirmation
before touching `build.toml`.  This keeps the build manifest intentional and
prevents untested or intermediate models from polluting the output tree.

## OCP Viewer — Dedicated Entry Point

Model class files must **not** contain `ocp_vscode` imports or
`if __name__ == "__main__":` viewer blocks.  Keep class files as pure class
definitions.  This rule is **CI-enforced** via `vibe_cading/tools/check_no_main_blocks.py`
(AST walker, runs in `.github/workflows/ci.yml`); a violating commit fails
the lint step.  No `vibe_cading/**/*.py` or `parts/**/*.py` file may import
`ocp_vscode` either — `vibe_cading/tools/view.py` is the only sanctioned `ocp_vscode`
consumer.

`view.py` is a *client*: it needs the standalone `ocp_vscode` viewer server
(`python3 -m ocp_vscode --host 0.0.0.0 --port 3939`) already listening on port
3939, which serves an interactive 3D viewer in a plain browser tab or an agent
session's internal browser with no IDE required. (When a session renders
interactive 3D objects directly, that is an acceptable alternative.) `view.py`
aborts with exit 1 when no server is reachable — except under `--export`, which
still writes the STEP and exits 0, so headless export needs no viewer. See
[docs/viewer.md](../docs/viewer.md).

Use the dedicated `vibe_cading/tools/view.py` entry point instead:

    python3 vibe_cading/tools/view.py <module.path.ClassName> [--params key=value ...]
    python3 vibe_cading/tools/view.py vibe_cading.rc.servo.sg90.Sg90Servo
    python3 vibe_cading/tools/view.py vibe_cading.rc.servo.sg90.Sg90Servo --params body_width=23.0

### Push to the viewer after every model change (standing instruction)

After any change to model or geometry code, push the affected class or assembly
to the live viewer as the closing step of that round.  This is the human
maintainer's **standing instruction** — it needs no per-turn confirmation and
must not be dropped because a round felt small.  The human inspects geometry in
the viewer; a round that ends without a push leaves them looking at the previous
shape and reasoning about a part that no longer exists.

**Delegation does not discharge it — the round ends at the report, not at the
subagent's return.** If geometry moved anywhere in the round — edited by you, by
a subagent you spawned, or reverted and restored so the *net* shape differs from
what the viewer last rendered — the agent writing the report to the human is
responsible for the push and its screenshot proof. A pointer in a role file
(e.g. the Developer's) makes the sub-round's push *also* expected; it never
transfers the obligation away from the reporting agent. Dual ownership is how
this reaches zero ownership. *(Triggering incident: round 74 of the PoweredUp-hub
work re-datumed the housing in Y and thickened a wall inside a spawned developer
subagent; the orchestrator reported the new dimensions to the maintainer with no
push, leaving them inspecting the pre-re-datum shape — in a session where that
same orchestrator had personally restored the viewer stack hours earlier.)*

**A sender-side success message is not proof of delivery.**  The standalone
`ocp_vscode` server is a pass-through relay with no store: it forwards the
payload to whatever browser is currently registered and silently drops it when
none is.  So `Showing <Class>` and exit 0 confirm only that the *server* accepted
the model — never that anything rendered (see *Gotchas* in
[docs/viewer.md](../docs/viewer.md)).  What counts as proof is a **round-trip
artifact read back from the viewer itself**: capture a screenshot after the push
(`ocp_vscode.save_screenshot`) and confirm the file exists and shows the new
geometry.  Without that, report the push as *attempted*, not as *delivered* —
claiming delivery on a sender-side message is a hallucinated action under §1.

Two mechanics that keep this honest:

- **Reset the camera on the push** (`Camera.RESET`).  A retained camera pose can
  frame a changed part so it looks unchanged, which turns the screenshot into a
  check that cannot fail (§4).
- A push helper that needs `ocp_vscode` directly may live under `tmp/`.  The
  no-`ocp_vscode`-import rule above scopes to `vibe_cading/**` and `parts/**`
  (that is what CI enforces); `tmp/` scratch is outside it.

### Class-scoped demos via `--demo` and `demo()` classmethod

A class may opt into a richer multi-shape demonstration (multi-instance
side-by-side, factory variations, helper-Workplane construction with
`to_cutter()` overlays) by defining a single classmethod:

```python
@classmethod
def demo(cls, **kwargs) -> list[tuple[cq.Workplane, str, str]]:
    """One-line summary of what the demo demonstrates."""
    instance_a = cls.from_size("M3", length=10, head_type="socket")
    instance_b = cls.from_size("M3", length=10, head_type="flat")
    return [
        (instance_a.solid.translate((-5, 0, 0)), "Socket", "royalblue"),
        (instance_b.solid.translate(( 5, 0, 0)), "Flat",   "gold"),
    ]
```

Trigger it with `--demo`:

    python3 vibe_cading/tools/view.py vibe_cading.mechanical.screws.metric.MetricMachineScrew --demo
    python3 vibe_cading/tools/view.py vibe_cading.mechanical.joints.snap_fit.CantileverSnapFit --demo
    python3 vibe_cading/tools/view.py <Class> --demo --export tmp/demo.step

Each returned tuple is `(solid, name, color)` — the same triple shape that
`assemble()` returns; `vibe_cading/tools/view.py` reuses the assembly path's palette
and positioning logic.  `--params key=value` is forwarded as `**kwargs`;
demos that don't read parameters simply ignore them.

**When to add a `demo()` classmethod:** add one only when a single-instance
`vibe_cading/tools/view.py <ClassName>` invocation is *insufficient* — i.e. the
demonstration genuinely needs a multi-instance comparison, a factory-built
non-default configuration, helper-Workplane construction (e.g.
`cq.Workplane().box(...).cut(joint.to_cutter())`), or a `to_cutter()` overlay
beside its corresponding `.solid`.  Trivial single-instance demos do **not**
earn a `demo()` — `vibe_cading/tools/view.py <ClassName> [--params …]` already covers
them, and adding a classmethod with one line of `cls()` ceremony is dead
weight.

**Signature contract:** `demo` MUST be a `@classmethod` with the exact
signature `def demo(cls, **kwargs) -> list[tuple[cq.Workplane, str, str]]`.
A class lacking `demo()` raises a helpful `AttributeError` from
`view.py --demo`.  The name `demo` is reserved by `vibe_cading/tools/engine_api/extractor.py`
and is excluded from the engine_api wire contract.

### Assembly modules

For assemblies that need multiple parts shown with positional offsets, create a
dedicated assembly module (e.g. `vibe_cading/lego_adapters/poweredup_hub/assembly.py`)
that exposes a top-level `assemble()` function returning a list of
`(solid, name, color)` tuples.  `vibe_cading/tools/view.py` will call `assemble()` when
`--assembly` is passed:

    python3 vibe_cading/tools/view.py --assembly vibe_cading.lego_adapters.poweredup_hub.assembly

`assemble()` is module-level (cross-class compositions); `demo()` is
class-scoped (single-class demonstrations).  Use whichever ownership shape
matches the demonstration.

## Known Modelling Pitfalls

### Chord-vs-arc ring (polygonal boolean cutters on cylinders)

**Symptom:** A thin ring of uncut material is left around a cylindrical body
after boolean-cutting with a series of polygonal wedge prisms (e.g.
approximating an annular cam ramp with N flat wedges).

**Root cause:** The outer (or inner) edge of each wedge cutter is a straight
line (chord) connecting two adjacent points on the cylinder's circle.  Chords
are always inscribed *inside* the arc, so the cutter never reaches the
cylinder surface between corner points.  The uncut material forms a thin
ring whose cross-section equals the **sagitta**:

    sagitta = r × (1 − cos(Δθ / 2))

For r = 5 mm and 72 steps (Δθ = 5°), this is only 0.005 mm — but OCCT
treats the cutter boundary as a new face, creating visible edges that the
tessellator highlights as a seam or ring even though the geometric gap is
sub-micron.

**Fix:** Extend the cutter radius by a small **overcut** (0.1 mm is
sufficient) beyond the nominal body boundary.  The excess is outside the
body and has no effect on the cut, but guarantees the cutter fully overlaps
the cylindrical surface.  Apply the same logic to inner radii (shrink by
overcut).

**General rule:** Whenever a boolean cutter's face is designed to be
*coincident* with an existing face of the target body, add a small overcut
(typically 0.05–0.1 mm) so the cutter extends *beyond* the target face.
Coincident faces are a well-known source of unreliable results in the OCCT
boolean kernel.

### Stair-step surface (flat-topped polygon approximation)

**Symptom:** A surface that should be smoothly curved (e.g. a sinusoidal
ramp) shows visible stair-step transitions between adjacent facets.

**Root cause:** Each wedge prism's bottom (or top) face is assigned a single
Z value evaluated at the wedge midpoint.  Adjacent wedges have *different*
midpoint Z values, creating discontinuous steps.

**Maximum step height:**

    Δz_max ≈ cam_lift × sin(2θ_steepest) × Δθ

For cam_lift = 2.5 mm and 72 steps (Δθ = 5°):  Δz_max ≈ 0.22 mm — within
typical FDM layer height (0.2 mm).  Increase step count for smoother result:
144 steps → 0.11 mm, 360 steps → 0.044 mm.

**Why the "obvious" fix fails:** The natural impulse is to evaluate the
surface function at each wedge *edge* angle (θ_lo, θ_hi) instead of the
midpoint, creating sloped bottom faces that form a C0-continuous surface.
**This breaks OCCT booleans.**  Adjacent sloped wedges share boundary edges
at identical (θ, Z) coordinates — effectively coincident faces.  Sequential
boolean cuts on such geometry produce split solids, negative volumes, or
void results.  Compound cuts (collecting all wedges and cutting once) also
fail.

**Fix:** Keep the midpoint (flat-topped) evaluation and increase the step
count if the stair-step height is unacceptable for the application.  The
flat-topped approach is safe because adjacent wedges have *different* bottom
Z values at their shared boundary, preventing coincident faces.

### Incomplete boolean cuts (floating wings / artifacts)

**Symptom:** Thin artifacts, floating "wings", or tabs of material are left behind at the extreme bounds of a part after performing a subtractive boolean cut.

**Root cause:** The base geometric block was extruded to the *absolute maximum bounding box* of the part design (e.g. extending all the way up to an inner, taller feature's height). However, the subtractive cutter tool didn't reach high enough (or deep enough) to completely engulf that maximum bounding box perfectly. This leaves behind a tiny, un-cut wafer of original material.

**Fix (Two approaches):**
1. **Additive bounding:** Do not extrude the main base geometry to the absolute highest/lowest point if that point only belongs to a small localized feature (like a central boss or disk). Extrude the main body only to its true functional height, and use `union()` later to add localized taller features.
2. **Infinite Cutter Overcut:** When building a cutter that bounds a part from the top or bottom (like a surface profile or ramp cutter), *always* extend its orthogonal extrusion height arbitrarily far beyond the body limits (e.g. `needed_h + 10.0` or `100.0` mm) to guarantee it cleanly clears the topmost/bottom-most bounds of the material. Never use precise/tight bounds for the "waste" side of a cutter.

### Blind Holes and Internal Geometry Under-visibility

**Symptom:** Counterbores, internal cavities, or snap-rings fail to appear inside a boolean-cut body, or leaving a zero-thickness planar wafer blocking the hole.

**Root cause:** Mismanagement of blind-hole cutters. If a cutter is designed to create a *blind* hole (stopping exactly inside a body), its terminal faces must *not* have an overcut (or it goes too deep). However, the entry face that sits flush with the solid's boundary must have an outward overcut (e.g. 0.01 mm). Furthermore, developers often fail to notice these bugs because standard external views (e.g. `iso_ne`) physically cannot see inside a blind hole.

**Fix:**
1. **Cutter Overcuts:** Apply an outward overcut securely on the *entry* bounds. The *terminal* bounds (bottom of the blind hole) must end precisely at the target dimension.
2. **Mandatory Slicing:** Never rely on external previews to validate holes with internal structures (like snap rings or internal counterbores). The Designer **must** instruct the Developer to use `section_slicer.py` through the hole axis (`--axis X` or `Y`) and read the report to statically verify the internal Z-steps and widths.

### Overcuts on the non-waste side (a cutter reaching into occupied space)

**Symptom:** A cutter sized correctly for its intended face silently destroys an
*unrelated* feature somewhere along its overcut direction. The part still passes
the single-solid check, still seats with zero interference, and the damaged
feature is usually buried inside the assembly where no external view shows it.

**Root cause:** The *Infinite Cutter Overcuts* convention above, and the
"never use precise bounds for the **waste** side of a cutter" rule, are both
correct — and both carry a qualifier that is easy to drop: they apply to the
side of the cutter that opens into **waste or void**. An overcut aimed at a
direction you have not checked is not a safety margin, it is an unbounded
subtraction. "Inboard of the wall is interior void" is exactly the kind of
assumption that is true when written and false two rounds later, once
something has been built in that space.

**Fix:**
1. **Every overcut direction must be bounded by something you have verified**,
   not by an assumption about what is there. Bound the cutter by the mating
   feature's own extent (the Cover's plate spans `[PLATE_Y_LO, PLATE_Y_HI]`, so
   a relief for its edge stops there) rather than by the part envelope.
2. **Name the overcut constant** when it is not obviously in free space, so the
   next reader sees a decision rather than a literal.
3. **Assert feature WIDTH, not just presence**, in whatever guards the feature
   the cutter passes near. A presence-only check passes a feature that has been
   reduced to a sliver.

*(Triggering incident: round 48's plate-edge relief used a 1.0 mm inboard
overcut on the assumption that the space inboard of the side wall was interior
void. Round 46 had built the tongue locating ribs there two hours earlier. The
overcut reduced a 1.850 mm rib to a 0.050 mm sliver; the housing was still one
solid, still seated at 0.000 mm³ interference, and the reference-conformance
score moved only 78.6% → 76.3% — small enough to read as noise. What caught it
was a lump-count assertion in an unrelated test.)*

### Implicit `extrude()` direction on a recess cutter

**Symptom:** A recess, counterbore, or pocket that should sink *into* a part sits on the wrong side of the entry face and removes almost nothing — the shoulder never forms, the bore stays at shaft diameter for the full wall, and the head gets no clearance. The part still builds, still passes `assert len(result.solids().vals()) == 1`, and still looks right in every external view, because the missing material is on the *inside*. Where the wrong side is open air the failure is pure under-removal; where it holds material, the same slip over-removes instead.

**Root cause:** `cq.Workplane.extrude(d)` extrudes along the workplane's **+normal** (+Z for `"XY"`) when `d` is positive, and that default is invisible at the call site: `cq.Workplane("XY", origin=(0, 0, z_entry)).circle(r).extrude(depth)` *reads* as "a recess of `depth` at `z_entry`" but spans `[z_entry, z_entry + depth]` — the wrong side whenever the material to remove lies *below* the entry face. An **offset** origin (e.g. `z_recess = -tolerance.free.axial`) hides it best, because attention goes to computing the entry Z and the direction is then never stated at all — but the offset only conceals the bug, it does not cause it: under a profile whose `free.axial` is `0.0` (the shipped `cnc`) the origin sits exactly at Z=0 and the defect is identical.

**Fix:**
1. **Anchor the workplane at the far end, or extrude a negative amount.** `cq.Workplane("XY", origin=(0, 0, z_entry - depth)).circle(r).extrude(depth)` puts the solid in `[z_entry - depth, z_entry]`. Whichever form you use, confirm *which side of the entry face the solid lands on* — that is the load-bearing fact, and the one thing neither the expression nor a reading of it makes visible.
2. **Cross-check the sibling branch.** Where one method builds the same recess two ways, the recess body must occupy the **same side of the entry face in both**, whatever primitive builds it (`extrude`, `loft`, revolve). A side that differs between two branches of one `if` means one is wrong.
3. **Assert WHERE the recess is, not merely THAT it exists.** A recess on the wrong side still has the right radius and volume — only its position is wrong — so any check blind to location passes it (*A Check That Cannot Fail Is Not A Check*, §4). A presence probe is fine **provided its location is one only correct geometry can occupy**. Expect the guard's shape to differ per accessor: a bare `zmax <= eps` reads clearly on a `.solid`, but on a `.to_cutter()` the through-overcut lifts the baseline to `_THROUGH_OVERCUT`, so the same form would have to hard-code that unrelated constant to stay meaningful — probing the recess annulus avoids the coupling. (The directional signal itself survives the overcut: pre- and post-fix `zmax` differ by exactly `head_depth`. This is about guard robustness, not detectability.)

*(Triggering incident: `CounterboreHole` (`vibe_cading/mechanical/holes.py`) carried this **twice, independently** — in `.solid` and again in `.to_cutter()`. One class making the identical slip in two methods is what marks it a footgun, not a typo. Note what was actually missing: the branch was **not** unexercised — `ToleranceGauge` had been driving an M3 socket-head cutter through it all along, and the fix moved that part's volume by 246.58 mm³. It lacked a *guard*, not a consumer. Guards now: `tests/test_cutter_overcut.py::test_counterbore_hole_cylinder_head_sinks_into_part` (bbox) and `::test_counterbore_hole_to_cutter_cylinder_head_sinks_into_part` (annulus probe) — the two shapes in Fix 3.)*

### Topological Validation (Floating Bodies)


**Symptom:** Thin slivers, floating geometric islands, or unattached pieces appear in the final build, which are disconnected from the primary solid. This often happens after boolean cuts or when unions fail to overlap correctly.


**Fix:**

1. **Programmatic Assertion:** The Developer must ensure that the final produced geometry consists of a single contiguous solid. Add a programmatic check at the end of parts that should produce a single object: `assert len(result.solids().vals()) == 1, "Expected single solid, got multiple pieces"`.

2. **Overlap:** Check that mating parts overlap completely before unions, and cut profiles fully sever material without leaving thin root remnants.

### Validating Internal Intersections and Mating Surfaces

**Symptom:** Unintended hooks, sharp lips, or attached slivers remain after complex boolean cuts, but they pass the standard floating-body topology check because they remain attached to the main solid. Furthermore, standard orthographic SVGs (like `top` or `front`) visually obscure these internal artifacts.

**Fix:**
1. **Visual Cross-Sectioning:** When writing or modifying boolean operations that form complex internal mating faces (such as gear teeth, ramps, and spring pawls), the Developer MUST generate a section slice through the active mechanism using `section_slicer.py` or export a 3D generic snapshot (e.g., `iso_ne`) with the obstructing cover/top-plates temporarily disabled.
2. **Programmatic Intersect Validation:** The Designer must task the Developer to programmatically compute the boolean intersection (`.intersect()`) volume between the two mating parts. If clearance is correctly applied, the intersection volume should be strictly equal to `0.0` or empty.

### 2D Array Sequence Validation (Polar Monotonicity)

**Symptom:** Unbounded tangent vectors applied to structural corner fillets in 2D profile generation cause the local geometry to "overshoot" available chord distance and violently whip backwards. This generates jagged, retrograde "hooks" that survive general extrusion/boolean topology checks completely undetected because they form a mathematically closed valid solid. Testing the abstract math curve prior to array concatenation does not catch these bounding overlaps.

**Fix:**
1. **Mandatory Monotonicity Check:** The Developer MUST run `vibe_cading/tools/check_polar_monotonicity.py <module.path.ClassName>._method_name` on any function returning a complex concatenated radial/polar 2D sequence (like ramps or gears). The script mathematically proves the finalized point sequence only moves forward without geometric back-tracking.
2. **Bounded Fillets:** Never feed infinite rays or raw vectors blindly into `_fillet_corner` when the shared segment between two adjacent bounds is physically limited. Always supply a literal adjacent real-world target vector coordinate, and ensure structural tools natively enforce maximum proportional bounds (e.g., capping tangent scaling at `< 0.49` length).


## Asset Validation

After generating or modifying a model, always validate it visually using the
preview tool:

    python3 vibe_cading/tools/preview.py <module.path.ClassName>

This writes orthographic SVGs to `tmp/preview/` (git-ignored):

| File | Projection |
|---|---|
| `<ClassName>_top.svg` | Plan view — looking down Z |
| `<ClassName>_front.svg` | Front elevation — looking along −Y |
| `<ClassName>_left.svg` | Side elevation — looking along −X |

The tool accepts optional constructor overrides via `--params key=value ...`
and a custom output directory via `--out DIR`.

**Choosing views**

Use `--views` to export any combination of named views:

    python3 vibe_cading/tools/preview.py <model> --views top front left right bottom
    python3 vibe_cading/tools/preview.py <model> --views iso_ne iso_sw   # 45° diagonals
    python3 vibe_cading/tools/preview.py <model> --views all             # every angle
    python3 vibe_cading/tools/preview.py --list-views                    # show all names

Available view names (run `--list-views` for the full list):

| Name | Camera direction |
|---|---|
| `top` / `bottom` | ±Z |
| `front` / `back` | ±Y |
| `left` / `right` | ±X |
| `iso_ne/nw/se/sw` | 45° diagonals from above |
| `iso_bot_ne/nw/se/sw` | 45° diagonals from below |

**Purpose of SVG previews**

The SVG output is **not** a code correctness check — it is a visual
comparison tool.  Use it **only** when a reference image or drawing is
attached to the task, to detect mismatches between the implementation and
the requirements.  Do not read SVGs back to "validate" a model when no
reference is provided.

**When reference images or drawings are attached to a task:**

**Step 0 — establish orientation before reading any numbers**

Do this for every view in the reference before extracting a single dimension:

1. **Identify the projection type**: orthographic (top / front / side
   elevation) or isometric / perspective.  Standard three-view drawings
   use plan (top), front elevation, and side elevation.

2. **Locate asymmetric orientation cues**: find a feature whose real-world
   position is unambiguous — gear shaft, cable connector, mounting holes,
   label text.  Determine which physical direction each cue implies.
   *Example: the SG90 gear boss/collar always sits at the shaft end of
   the body.  If the collar is at the bottom of a side-elevation view,
   the servo is shown upside-down.*

3. **Establish the axis mapping** — which drawing direction (+X / +Y on
   paper) corresponds to which model axis, and whether any are flipped.
   *Example: servo shown upside-down → drawing-down = model +Z (toward
   collar); drawing-up = model Z = 0 (connector end).*

4. **Re-read every annotated dimension through that mapping** before
   comparing it to a model constant.  A stack of dimensions in a drawing
   must be read in the correct order (top-to-bottom in drawing ≠
   always bottom-to-top in model Z).
   *Example: stacked dims `4.3 / 2.4 / 4.2 / 17` reading from
   drawing-top (connector end = model Z = 0) gives tab bottom at
   model Z = 4.3 mm — NOT 17 mm, which is the large segment at the
   far (collar) end.*

**Steps 1–5**

1. Choose views that match the orthographic projections shown in the
   reference (e.g. top/front/left for a standard three-view drawing).
2. Run the preview tool immediately after building the model.
3. Read back each SVG file — SVG is plain XML, any agent's file-reading
   capability works.  Path coordinates are in mm-scale model space.
4. Compare each view against the corresponding projection in the reference.
   Check: overall bounding-box dimensions, feature positions, holes.
5. If discrepancies are found, correct the constants in the model, rebuild,
   and re-run the preview tool until the SVG matches the reference.

**Choosing views**

- **Default** (top + front + left) matches the standard three-view drawing.
- Add `right` and `back` when the part is **asymmetric** in both X and Y.
- Add `bottom` when the underside has pockets, bosses, or connectors.
- Add iso views (`iso_ne`, `iso_sw`) when the reference shows a 3D
  perspective or when 3D features (chamfers, snap posts, bosses) are
  ambiguous in plan/elevation.
- Use `all` only as a last resort — it generates 14 SVGs and is slow.

## Reverse-engineering from STEP files

When a reference STEP file is provided, extract geometry programmatically
before writing any model code.

### STEP analysis tools

All tools live in `vibe_cading/tools/` and accept a `.step` / `.stp` path as the first
argument.  Every tool supports `--json` for machine-readable output.

| Tool | Purpose | Key flags |
|---|---|---|
| `step_summary.py` | Body count, topology counts, bounding box, volume, centre of mass | `--json` |
| `face_catalog.py` | Classify every face by surface type with geometry details | `--type Cylinder`, `--min-area`, `--summary` |
| `hole_finder.py` | Detect cylindrical holes and bosses; diameter, depth, axis, centre | `--grid 8`, `--type holes\|bosses` |
| `face_distances.py` | Perpendicular distances between parallel planar faces | `--axis Z`, `--unique`, `--max-dist` |
| `section_slicer.py` | Slice at one or more planes, export 2D cross-section SVGs; `--report` prints a table of edge types, radii, and centres per slice | `--axis Z --at 5 10`, `--sweep 3`, `--report` |
| `step_preview.py` | Orthographic SVG previews (same as `preview.py` but for STEP files) | `--views top front left` |
| `boolean_diff.py` | Volume comparison via boolean A−B / B−A | `--model`, `--align-bbox`, `--export` |
| `surface_diff.py` | Two-sided **surface** deviation, incl. non-watertight meshes (STL); region-scoped, station-ranked | `--region`, `--sweep`, `--ray`, `--worst`, `--json` |

**Workflow**

1. **Run `step_summary.py`** first to get the overall envelope, body count,
   and volume.  This establishes the coordinate system orientation.
2. **Run `step_preview.py --views iso_ne iso_sw`** immediately after
   `step_summary.py`.  Iso views reveal rotationally-symmetric features
   (offset bosses, secondary cylinders, snap rings) that are invisible or
   ambiguous in flat orthographic projections.  Inspect the SVGs before
   extracting any dimensions.
3. **Run `face_catalog.py --summary`** for a type breakdown, then
   `--type Cylinder --min-area 5` to find significant cylindrical features.
4. **Run `hole_finder.py`** to catalogue all holes and bosses with precise
   diameters, depths, and centres.  Use `--grid 8` for Lego alignment checks.
5. **Run `face_distances.py --unique`** to extract wall thicknesses, tab
   heights, and other parametric dimensions.
6. **Run `section_slicer.py`** when internal geometry (pockets, ribs) is
   ambiguous from face data alone.
7. **Process objects large → small** (per the Agent Behavior rule above):
   identify the main body, then tabs/flanges, then bosses/collars, then
   holes and chamfers.
8. **Establish the coordinate mapping** between the STEP coordinate system
   and the model coordinate system before comparing any numbers.  STEP
   files often use a different origin or axis orientation.
9. Place any temporary analysis scripts under `tmp/`, never in the repo root.

**Choosing between `boolean_diff.py` and `surface_diff.py`**

They answer different questions and neither replaces the other:

- **`boolean_diff.py`** — *how much* volume differs. Needs **watertight solids**
  on both sides; against an open mesh it returns all-zero / Jaccard 0, which is a
  failed measurement, not a match. Use it for STEP-vs-STEP or STEP-vs-model.
- **`surface_diff.py`** — *where* and *which way* the surfaces differ. Works on
  triangles, so a mesh / STL / scan reference is fine. Reports the two directions
  separately (`reference → ours` = what we're **missing**; `ours → reference` =
  what we **invented**) because they call for opposite fixes and a symmetric mean
  hides both. `--region` scopes it to one component — essential when a small,
  delicate feature would otherwise be averaged away by the bulk of the part —
  and `--sweep` ranks every cross-section station so the *data* picks which slice
  to inspect rather than the agent picking a flattering one. `--ray` prints raw
  surface crossings along a line, valid on open meshes where parity is undefined.

`surface_diff.py` refuses to report agreement for a region either shape does not
occupy, raising `InconclusiveRegion` instead — see the *Positive Control Before
Any Absence Claim* rule above; an empty probe reporting "no difference" is the
failure mode it is built to prevent.

**Per-component reference conformance ([`reference_contracts.toml`](../reference_contracts.toml))**

A whole-part similarity number cannot be enforced, because it conflates
*unintended drift*, *deliberate deviation* and *reference artifacts we never
meant to copy* — only the first should fail a gate. `reference_contracts.toml`
registers **components** (name, region AABB, model, reference, minimum
agreement) together with explicitly declared deviations, and
`vibe_cading/tools/check_reference_conformance.py` enforces them. Rules:

- An `accepted_deviation` MUST state `what` and `why`; one without a reason is
  indistinguishable from drift someone stopped fixing, and the checker rejects
  it. Give it a `region` to exclude its samples from scoring — that is what
  makes the declaration load-bearing rather than a comment.
- An **open gap** is declared WITHOUT a region, so a real shortfall keeps
  counting against the score instead of being defined away.
- `--update` may only ever RAISE a floor. Lowering one to accommodate a
  regression is how this project shipped a non-functional latch (an accepted
  bound widened across rounds while the premise stayed wrong); it must be a
  reviewed edit with a written reason.
- References derived from third-party geometry are not committed, so those rows
  SKIP WITH NOTICE and are contributor-local checks, never CI gates. The checker
  says so on every run rather than implying coverage it lacks.

**Feature reconciliation (mandatory before volume comparison)**

After running the analysis tools and writing the model, **reconcile every
significant feature** detected by `hole_finder.py` and `face_catalog.py`
against the model code.  A feature is "significant" if its diameter ≥ 1 mm
or its area ≥ 5 mm².

1. List every boss and hole from `hole_finder.py` output (ignore R < 0.5 or
   features that are clearly edge fillets / chamfer arcs from `face_catalog`).
2. For each feature, identify the corresponding model method or constant.
   If no match exists, the feature is **unmodelled** — flag it.
3. Present a checklist to confirm coverage before running `boolean_diff.py`:

       ✓ Main body             → _main_body
       ✓ Collar R=6.3          → _add_collar
       ✗ Gear boss R=2.5       → NOT MODELLED   ← implement this
       ✓ Shaft R=2.3           → _add_shaft
       ✗ Shaft bore R=0.9      → NOT MODELLED   ← implement this

4. Implement any unmodelled features before proceeding to the volume check.

This step prevents features from being *detected but never implemented* —
the failure mode that caused the gear boss, shaft bore, and corner bores
to be omitted in earlier iterations.

**Volume / boolean comparison as a quantitative check**

After building the model, compare it against the STEP reference:

    python3 vibe_cading/tools/boolean_diff.py reference.step module.ClassName --model --align-bbox

This reports volume delta, intersection, missing/extra material, and Jaccard
similarity.  Use `--export` to write residual STEP files for inspection.

A volume delta under 1 % indicates a good dimensional match.  Remaining
difference is usually fillets, chamfers, or small features intentionally
simplified in the parametric model.



## Parameter Sweeps and Test Fits
When generating gauge blocks, parameter sweeps, or test fits to dial in tolerances for a user:
- **Minimize Material Waste:** Make parts as compact as physically possible. Pack holes tightly, use thin walls, and apply the minimum necessary extrusion depth.
- **Explicit Labeling:** Etch or extrude labels (e.g., text showing variant sizes like "4.60") directly onto the part using `cq.Workplane.text()`. Do not rely solely on positioning or arbitrary notches to communicate variants. (Note: Group all text into a single unioned string before applying a `.cut()` or `.union()` to avoid stalling the OCCT boolean kernel).

## Constants & Tolerances

- When modifying or creating constants in `vibe_cading/lego/constants.py` that describe 3D printed friction fits or clearances (e.g. hole diameters, axle thickness), you must wrap the hardcoded default in `os.getenv("VARIABLE_NAME", "default")` and cast it to float. This allows users to tweak dimensions in a `.env` file without modifying source tracked code.
- Avoid introducing third-party pip dependencies like `python-dotenv` for this. The `constants.py` file should implement its own simple standard library file parser (e.g. reading lines that contain `=`).
- **Material-Specific Screw Tolerances:** When designing an object that mounts using generic screws, the implementation's `__init__` should accept a `material` (or `profile`) string keyword argument (default `"PLA"` / `"fdm_standard"`). It should use `from vibe_cading.print_settings import get_profile` to resolve a `ToleranceProfile`, and pass it as `profile=...` to any screw `.to_cutter()` method.  The profile carries radial and axial allowances per fit grade — do not hardcode fixed manual clearance float values or thread separate `radial_allowance` / `head_recess_depth` parameters through call sites (those legacy helpers are gone).

## Licensing & Open Source
- **AGPLv3 Headers:** Any new Python file created in `vibe_cading/` (including `vibe_cading/tools/`) or `examples/` MUST include the AGPLv3 header at the very top (enforced by `vibe_cading/tools/check_license_headers.py`). Look at an existing file for the exact text containing "vibe-cading is free software: you can redistribute it and/or modify". Empty `__init__.py` files are exempt; `parts/` is optional and not CI-enforced.
- **Release versioning:** The pip package follows SemVer — `pyproject.toml` `[project].version` is the single source of truth (re-exported as `vibe_cading.__version__`), bumped in the **same PR** that changes the public surface; the 40-char `vibe_cading.__commit__` SHA is build provenance, not the version. Full policy and release-cut process: [docs/releasing.md](../docs/releasing.md).
