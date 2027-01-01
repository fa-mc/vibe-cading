# Instruction Lineage

Provenance for rules in [vibe/INSTRUCTIONS.md](INSTRUCTIONS.md): the triggering
incidents, directives, and superseded history that explain *why* a rule exists
and what it has survived. Nothing loads this file at cold start — the live rule
keeps at most one line of *why* and points here.

**Conventions.** One `##` heading per rule, matching the rule's bold name; the
authoring rule is *Instruction-Graph Changes* in `vibe/INSTRUCTIONS.md` §5.

---

## Functional 2-Seat + Ad-Hoc Workers Workflow (Retiring `admin` / `designer` / `tl` / `developer`)

*Added 2026-12-15; reviewer persona & seat framing superseded 2026-12-31 — see
[Lens-Based Pre-PR Verification](#lens-based-pre-pr-verification-retiring-vibeagentsreviewermd-persona--seat-framing)
below.* Replaced the original four shipped role personas
(`vibe/agents/{admin,designer,tl,developer}.md`, plus the retired `core-agents`
"Golden Set" upstream baseline sync) with a functional 2-seat + ad-hoc workers
architecture: the **Main Agent** (`strong`, operating across phase gates without
persona walls), a single shipped **Independent Reviewer** persona
(`vibe/agents/reviewer.md`, `strong`, fresh context), and untemplated ad-hoc
**Scouts** (`cheap`) and **Workers** (`mid`) for context isolation and parallel
fan-out.

*Why the 4-role split stopped earning its keep:*
1. **Artificial walls in Code-CAD:** `designer` already had to write CadQuery /
   `build123d` probes to generate visual-contract SVGs and verify DfAM/kinematic
   checks, yet was barred from authoring production classes — causing throwaway
   probe → prose spec → re-implementation double work.
2. **Tier inversion:** `designer` and `developer` were pinned to `mid` while
   `admin` sat on `strong` forbidden from writing briefs or code — putting lower
   capability on the hardest 3D spatial and OCCT B-Rep work.
3. **Pre-code review multiplication:** `_template_design.md` (inherited from
   `core-agents`) forced three separate fresh-context Step 3.5 reviewers (`TL`,
   `Developer`, `Designer`) across multiple rounds (~9 review spawns on a
   multi-PR backend-agnostic API brief before a line of code compiled),
   mostly overlapping on empirical live-source checks now covered quickly by one
   adversarial `reviewer` plus fast local/CI gates (~2 min CI, `dfam_check.py`,
   `render_png.py`, visual-contract freshness).
4. **Cold-start bloat & `core-agents` deprecation:** Loading 103 KB of
   `vibe/INSTRUCTIONS.md` plus 34 KB of role personas on every spawn burned tens
   of thousands of tokens per task, and `core-agents` itself was being
   deprecated.

*What was deliberately kept:* Fresh-context adversarial independence (no
self-review), human design gates (brief + visual-contract SVG before coding
non-trivial CAD parts), explicit tier naming on ad-hoc spawns, and pre-code
independent review (1 `reviewer`, not 3) for large architectural /
shared-contract briefs.

## Modularization of `vibe/INSTRUCTIONS.md` (`vibe/references/`)

*Added 2026-12-15.* Maintainer explicitly opted to split the 103 KB (814-line)
cold-start `vibe/INSTRUCTIONS.md` into a lean always-loaded core (~20–25 KB)
plus four on-demand reference modules under `vibe/references/`
(`cad-pitfalls.md`, `step-and-validation.md`, `viewer-and-demos.md`,
`git-and-pr-policy.md`), superseding the 2026-09-02 "no retro-extraction"
stance once `core-agents` sync constraints were dropped. Every operative rule,
hard-won CAD pitfall, git/PR clause, and viewer/STEP procedure was preserved
intact in its reference module (with a standing trigger pointer in core
`INSTRUCTIONS.md`), and historical incident narratives previously inline in §4
are archived below so zero provenance is lost.

## Detect-and-Surface a Needed Reframe (Frame-Check)

*Archived provenance (moved from inline `INSTRUCTIONS.md` §4 on 2026-12-15).*
Triggering incident: a cross-host determinism investigation held a "make the
inputs byte-equal to isolate the hardware variable" frame through a pre-gate
failure, caveated "this does NOT validate data correctness," then offered a
mechanism-only menu that omitted the correctness question — which was THE
question: one host's inputs were *wrong*, not merely *different*. The human
supplied the reframe; the frame-check discipline surfaces it first.

## A Check That Cannot Fail Is Not A Check

*Archived provenance (moved from inline `INSTRUCTIONS.md` §4 on 2026-12-15).*
Triggering incident: a latch's retention was certified by
`assert seated_interference > 0.0` with the comment "proof it exists at all".
No geometry could fail that assertion except a part that had drifted apart
entirely — and the latch it certified engaged nothing at all, for 25 rounds.

## Verification Samples Must Be Chosen By The Data

*Archived provenance (moved from inline `INSTRUCTIONS.md` §4 on 2026-12-15).*
Triggering incident: a latch was repeatedly verified by a section at
`X = hook_pitch/2 + hook_width/2` — the hook's own centreline, the single most
self-similar plane on the feature and structurally blind to everything varying
along X. Sweeping and ranking put the worst stations at the hook's edges and
found the real defect immediately.

## Positive Control Before Any Absence Claim

*Archived provenance (moved from inline `INSTRUCTIONS.md` §4 on 2026-12-15).*
Triggering incident: a latch's retention was declared absent ("the barb grabs
air", `barb ∩ housing = 0.000 mm³`) from a bead built on `cq.Workplane("XZ")`,
whose normal is global −Y; the offset displaced the bead along −Y instead of +X
and `.center()` was fed a global-Y value as a local-X coordinate, placing it
entirely outside the part. Re-measurement showed 3.701 mm³ seated interference.
The error survived because it agreed with the reviewer's expectation — a
positive control breaks that confirmation loop.

## Cross-Host Reproducibility Verification & Visual Contract `cq.text()` Rule

*Archived provenance (moved from inline `INSTRUCTIONS.md` §4 & §Visual Contract
on 2026-12-15).* PR #19's freshness check passed 9/9 in a same-container clean
worktree (which neutralized gitignored files but shared host fonts/freetype)
yet failed 6/9 in CI — exactly the 6 text-bearing gauge contracts, while the 3
text-free beam contracts reproduced under the same OCCT version. Led to both
the cross-host certification rule and `labels: bool = True` (`labels = false` in
`visual_contracts.toml`).

## Reference-Doc Freshness

*Archived provenance (moved from inline `INSTRUCTIONS.md` on 2026-12-15).* The
2026-06-20 docs-accuracy pass found wrong axle dimensions, six dead
`calibrate.py` links, drifted line-anchors, and renamed methods (`.to_cutter` →
`.pocket`) accumulated because nothing tied code changes to doc refreshes.

## Instruction-Graph Changes — Lightweight Path, Mandatory Fresh-Context Review

*Added 2026-09-02.* Adopted from a maintainer-side workflow review: instruction
edits were routing either through the full design flow (whose requirements and
design gates degenerate on a user directive) or, more often, through no review
at all — the author drafting and self-applying a new rule. The first
fresh-context review run under this rule caught three cold-start contradictions
in its own introducing diff across three BLOCK rounds before an APPROVE, which
is the evidence the independence property is load-bearing.

## Orchestrator-Brain Routing — Delegate by Default, Size Every Seat Explicitly

*Added 2026-09-02; evolved 2026-12-15 into the functional 2-seat Seats & Capability Tiers model.*
The measured failure it closes: a spawn with no tier named inherits the
orchestrator's model, so routine scans and drafts silently ran on the most
expensive tier with no quality gain and no visible signal, because the spawn
succeeds either way. The review-seat carve-out (never escalate a review with a
pointer to the prior attempt) is the same independence property *Fresh-context
isolation for review subagents* protects.

## Conserve Context Window

*Changed 2026-09-02 (provenance split); expanded 2026-12-15 (full modularization
into `vibe/references/`).* Originally bounded cold-start growth only for *new*
rules by keeping at most a one-line *why* inline and routing full narratives
here. On 2026-12-15, the maintainer approved full modularization of the
reference-heavy CAD/viewer/STEP/git sections into on-demand `vibe/references/`
files so every cold-start session and subagent pays ~70% fewer tokens while
retaining every rule intact.

## PR Merge After Independent Review & Green CI (Autonomous Squash-Merge)

*Added 2026-12-15.* Adopted after PR #104 (`feat/agent-self-verify-tooling`):
fresh-context independent review (`APPROVE WITH COMMENTS`) and all 5/5 GitHub
Actions checks succeeded, yet `gh pr merge 104 --squash` failed solely because
the repository's `main protection` ruleset requires `pull_request` review
approval and GitHub forbids a single-maintainer author account from
`--approve`-ing its own PR. The maintainer directed codifying the resolved
workflow — post the independent fresh-context review summary to the PR
(`gh pr review --comment`), verify all CI checks pass, and squash-merge using
the ruleset's configured admin bypass (`--squash --admin`) — to minimize
human-in-the-loop friction while strictly forbidding `--admin` from bypassing
failing CI, merge conflicts, human change requests, or policy/release human
gates.

## Backend Isolation & Interop

*Added 2026-12-16.* Codifies the architectural invariants shipped across PRs
#107 (Phase 1: `vibe_cading/geometry/` `Solid` / `BBox` / `GeometryError` /
pure-OCP HLR SVG renderer, unified `vibe_cading/protocols.py`, `resolve_profile`,
pure-OCP CLI/MCP tools, `check_backend_isolation.py`), #108 (Phase 2 / `0.5.0`:
library-wide `Solid` & `resolve_profile` cutover, OQ3 protocol-drift fixes,
kernel-free `screws/constants.py`, PEP 562 lazy package `__init__.py` exports,
`engine_api.json` Schema `1.2`), and #109 (Phase 3 / `0.5.1`: `[build123d]`
optional extra, multi-stage `docker/Dockerfile` `build123d` stage, native
`build123d` pilot `CableClip`, `--backend` visual-contract filtering, and
zero-CadQuery `ci/test-build123d` job).

*Why the boundary rule is CI-enforced:* Early package `__init__.py` eager
imports and raw `cq.Workplane` return types coupled every caller, tool, MCP
handler, and protocol to `cadquery`. Isolating backend imports behind `Solid`
(zero-copy OCCT `TopoDS_Shape` interop via `Solid.from_native()` /
`.to_cadquery()` / `.to_build123d()` / `.to_ocp()`), pure-OCP tooling + HLR SVG
rendering (verified byte-identical at 5,357/5,357 bytes between CadQuery and
`build123d` on `tests/fixtures/canonical_box_with_hole_iso_ne.svg`), and
two-layer AST + clean-subprocess guards (`check_backend_isolation.py`) ensures
components can be authored in either CadQuery or `build123d` — and installed
with zero `cadquery` present — without breaking public contracts.

*Updated 2026-12-19 (PR #119):* Extended `check_backend_isolation.py` with leaf
Layer B coverage (`vibe_cading.design.{schema,assets,protocol}`,
`vibe_cading.geometry.glb`, `vibe_cading.lego.constants`,
`vibe_cading.tools.design_build`) and a strict static AST guard rejecting
`OCP`, `trimesh`, and `manifold3d` across `vibe_cading/design/`,
`vibe_cading/geometry/glb.py`, `vibe_cading/print_settings.py`,
`vibe_cading/lego/constants.py`, and `vibe_cading/mechanical/screws/constants.py`
so downstream lightweight services and mesh workers can import shared contracts
and nominal dimension tables without pulling OpenCASCADE.

## Worktrees (Always Isolated)

*Added 2026-12-17.* Standardized on mandatory per-task git worktrees under
`.worktrees/<slug>` inside the primary checkout (leaving the primary checkout as
a clean `main` anchor).

*Why in-repo `.worktrees/<slug>` rather than a parent container directory or single checkout:*
1. **Concurrent-session safety:** Assuming a single session operating on one
   working tree causes branch switches, staging state, `build.py` outputs, and
   `tmp/` scratch to collide whenever two sessions run in parallel.
2. **Standard clone layout & tool discovery:** Keeping the repository root
   itself as a direct git checkout matches standard open-source `git clone`
   ergonomics and ensures tools whose rule/workspace discovery walks upward to
   `.git` keep every active worktree inside the project root.
3. **Defense-in-depth exclusions & safety:** Committing `/.worktrees/` to
   `.gitignore`, `.dockerignore`, `.flake8`, and `pytest.ini` (`norecursedirs`
   as explicit defense-in-depth alongside pytest's built-in `.*` skip) prevents
   linters, test collectors, and Docker build contexts from walking nested
   worktrees; verifying `git rev-parse --show-toplevel` guards against leftover
   non-worktree directories silently targeting the main clone; banning
   doubled-force `git clean` (`-ff` / `clean.requireForce=false`) prevents
   wiping nested worktrees; and reading/writing non-secret
   `print_profiles_user.json` via
   `${XDG_CONFIG_HOME:-~/.config}/vibe-cading/print_profiles_user.json` (in both
   `print_settings.py` and `calibrate.py`) avoids fragile cross-worktree
   symlinks and prevents worktree teardown from wiping calibrations on the host.

## Exporting Models — Confirm Profile / Filament First

*Added 2026-12-18.* Added by maintainer directive after printing parts in TPU 72D
that came out with loose holes because the then-active maintainer-local
`PRINT_PROFILE` default (`slip.radial = 0.11`) was looser than needed for TPU 72D.
Asking the user to confirm which tolerance profile or filament to export under
(whenever not already specified in the request), always passing the confirmed
profile explicitly (avoiding cwd-dependent `.env` drift across worktrees), and
surfacing `build.toml` / class-default targets that pin `profile`/`material` and
ignore `PRINT_PROFILE` catches mismatched filament tolerances before slicing and
printing — without interfering with canonical `fdm_standard` visual-contract
renders or calibration gauges whose constructors take no tolerance profile
(profile-dependent gauges such as `AxleCrossHoleGauge` remain covered by the rule).

## Chat-Native Visual Proof & Retiring Mandatory Track 2 Briefs / Visual Contracts

*Changed 2026-12-18.* Adopted by maintainer directive to align verification with
chat-first AI sessions (no VS Code IDE or `:3939` viewer daemon) and remove
unnecessary boilerplate on everyday Track 2 parts:

1. **Removed `vibe_cading/tools/view.py` and `ocp_vscode`:** The standalone
   `ocp_vscode` WebSocket relay required an IDE or running background server
   plus an open browser tab, and routinely sat unreachable in headless chat
   sessions (forcing waivers on every PR). Replaced with two chat-native,
   server-free tools: headless Phong-shaded 4-view PNG contact sheets
   (`vibe_cading/tools/render_png.py --sheet`) as the default standing visual
   proof after geometry changes, and a zero-server, zero-CDN offline HTML5 WebGL
   + binary glTF 2.0 (`.glb`) exporter (`vibe_cading/tools/render_3d.py`) for
   interactive click-to-orbit inspection (pure stdlib + `Solid.tessellate()`,
   working identically in CadQuery and zero-CadQuery `build123d` installs).
   Tightened `.github/workflows/ci.yml` to ban any `ocp_vscode` import under
   `vibe_cading/` or `parts/`.
   *Preserved provenance for the standing visual-proof & non-delegation rules:*
   (a) The 2026-05-17 `LegoTechnicBeam` hole-axis error passed four text-only
   reviews before visual inspection caught it — which is why shaded visual
   inspection after every geometry change remains mandatory even after retiring
   mandatory Track 2 SVG contracts; (b) in round 74 of the PoweredUp-hub work,
   a subagent re-datumed a housing and reported new dimensions without fresh
   visual verification, leaving the user inspecting stale geometry — which is
   why delegation to a subagent never discharges visual inspection from the
   reporting agent.
2. **Retired mandatory Track 2 design briefs & byte-pinned visual contract SVGs
   (replaced formal Track 2 brief+SVG Human Design Gate with chat go-ahead):**
   Everyday single-part changes (Track 2) now align on requirements and key
   dimensions in chat with an explicit go-ahead before coding (retiring the
   formal brief + `_iso_ne.svg` Human Design Gate on Track 2) and rely on
   shaded PNG sheets (`render_png.py --sheet`), `dfam_check.py`,
   `section_slicer.py`, unit tests, and fresh-context independent review rather
   than committing a design brief and byte-pinned HLR SVG for every part.
   Formal design briefs, pre-code independent review, and the formal Human
   Design Gate remain required for Track 3 (large architectural,
   shared-contract, multi-part assembly, or multi-PR changes), and existing
   entries in `visual_contracts.toml` remain CI-enforced so historical models
   keep regression protection.

## Engineering Skills Expansion (`structural-integrity`, `material-selection`, `parametric-design-ux`, `mesh-remix`)

*Added 2026-12-18.* Added four tool-agnostic design and verification skills alongside
`dfam-fdm` (`vibe/skills/{structural-integrity,material-selection,parametric-design-ux,mesh-remix}/`)
and indexed them in `AGENTS.md` and `vibe/INSTRUCTIONS.md`.

*Why these four skills:* General-purpose coding agents write CAD scripts competently
but still fail reliably at physical engineering judgment (anisotropy, creep,
stress concentrations, material limits), layman-safe parameter APIs (exposing raw
internal floats or uncoupled slider bounds), and deciding when to wrap/remix an
external STL/STEP rather than reverse-engineering thousands of lines of code.
Packaging those rules with explicit falsifiers and positive-control-first
verification checks aligns `vibe-cading`'s open-source value with shareable
parametric design hosts: `vibe-cading` acts as the durable engineering-skills and
generator SDK while downstream web/customization services expose safe,
tolerance-calibrated Designs to non-CAD users.

## Primary-Checkout `local/` User Config & Retiring Batch `build.py`

*Added 2026-12-18.* Replaced the XDG-first `print_profiles_user.json` default
(PR #111) with a single gitignored `<primary_checkout_root>/local/` directory
holding non-secret per-user config (`print_profiles_user.json`, `presets.toml`),
and replaced batch `build.py` → `output/` with a curated 6-entry public example
`build.toml`, layered `vibe_cading/tools/presets.py`, on-demand
`vibe_cading/tools/export.py`, additive MCP `1.2` (`list_presets` and
`compile_model(preset=...)`), and multi-backend `tests/test_topology.py`.

*Why:* XDG `~/.config/vibe-cading/` was invisible inside `docker/compose.yaml`
bind-mounts and harder to sync with the checkout (e.g. via a private companion
repo, Gist, or Syncthing), while pure-stdlib `.git`/`commondir` parsing in
`vibe_cading/_user_config.py` shares `local/` across every `.worktrees/<slug>`
worktree without symlinks (retaining XDG as fallback for wheel-only installs).
Meanwhile, batch-building `output/` wasted disk, tangled maintainer presets with
CI topology checks, and hid backend-specific targets behind a CadQuery-centric
runner. Keeping `.env` separate at repo root ensures secrets never enter a
synced `local/` folder, and pinning `VIBE_USER_CONFIG_DIR` + `=""` env vars in
`tests/conftest.py` and `check_visual_contract_freshness.py` prevents `.env`
`os.environ.setdefault` or local overrides from shadowing `fdm_standard`.

## Permissive License Transition (`AGPL-3.0-or-later` → `Apache-2.0`) & CLA Retirement

*Changed 2026-12-18 (explicit human policy sign-off).* Transitioned `vibe-cading`
from `AGPL-3.0-or-later` to `Apache-2.0` (adding root `NOTICE`, updating
`pyproject.toml` to `0.7.0` / `Apache-2.0`, switching `.py` headers and
`vibe_cading/tools/check_license_headers.py` to `# SPDX-License-Identifier: Apache-2.0`,
and retiring `CLA.md`, `signatures/`, and `.github/workflows/cla.yml`).

*Why:* An exhaustive `git log` + `git blame` audit across all tracked files
confirmed zero surviving external-contributor lines on the transition commit
(`RSon130` and `xing-cqkd` devcontainer/viewer files were removed in PRs #102
and #114, and the sole remaining unused `xdg-utils` line carried over when
`.devcontainer/Dockerfile` moved to `docker/Dockerfile` in PR #82 was removed
in this transition). Moving Core to `Apache-2.0` lets creators and
downstream services safely import Core SDK primitives, cutters, and skills into
both open-source and proprietary/commercial designs without copyleft friction,
while retaining patent grant/retaliation (§3), trademark protection (§6),
attribution (`NOTICE`, §4(d)), and built-in inbound = outbound contributions (§5)
that retire the CLA workflow cleanly.

## AI-Agent Positioning & Planned CadQuery Deprecation in Favor of `build123d`

*Changed 2026-12-19 (maintainer direction).* Updated repo docs (`README.md`,
`CONTRIBUTING.md`, `pyproject.toml`) and `vibe/INSTRUCTIONS.md` §6 to position
`vibe-cading` explicitly as a Code-CAD engine and engineering-skills toolkit
built for AI agents (dropping "for humans" framing), record the strict
zero-`OCP` contract boundary (`vibe_cading/design/`, `geometry/glb.py`,
`print_settings.py`, nominal `constants.py`), and state the roadmap to deprecate
CadQuery in favor of `build123d` (preferring `build123d` for new models while
preserving existing CadQuery models untouched behind `Solid`).

*Why:* `cadquery` (`cadquery-ocp` + VTK) and `build123d` (`cadquery-ocp-novtk`)
conflict in the shared `OCP` namespace, forcing dual virtualenvs and heavier
sandbox images. With `Solid`, zero-server `render_3d.py` / `glb.py`, `design/`,
and `ci/test-build123d` all running CadQuery-free, steering new authoring to
`build123d` avoids expanding the 65-file CadQuery footprint without incurring
a risky 22k-line rewrite of calibrated legacy parts.

## Streamlined Part-Design Workflow, Pre-PR Review & Visual-Contract Retirement

*Changed 2026-12-19 (explicit human policy sign-off).* Overhauled the agent
instruction graph to match modern model capabilities and separate non-professional
end-user part design from repo maintenance:

1. **Standalone end-user workflow (`vibe/workflows/design-part.md`):** Most
   part-design users are non-professionals who should not be overwhelmed with
   CAD/DfAM details or mid-build HITL gates. Intake now uses at most 1–3
   plain-language questions plus an optional fast annotated 2D SVG draft when
   layout could be misread; once intent is confirmed, the agent owns all
   unrequested engineering choices silently via `vibe/skills/*`.
2. **Trimmed `vibe/INSTRUCTIONS.md` & retired formal Track 1–4 / templates:**
   Removed the 4-track gate matrix, Track 3 Human Design Gate, pre-code brief
   reviews, and `vibe/templates/` + `docs/templates/` boilerplate, compressing
   core repo instructions from 160 lines to ~75 lines of load-bearing safety,
   verification, and OSS invariants.
3. **Risk-tiered pre-PR review (replacing post-PR review):** Narrowed
   `vibe/agents/reviewer.md` to what CI cannot enforce (logic/edge cases,
   contracts, kinematic/CAD reasoning, instruction coherence) and moved it to a
   single local pre-PR diff pass on non-trivial changes (skipping trivial fixes
   and the redundant post-PR review/comment cycle).
4. **Retired visual contracts & demoted standing PNG proof:** Removed
   `visual_contracts/`, `visual_contracts.toml`,
   `vibe_cading/tools/check_visual_contract_freshness.py`, and the separate CI
   `build-and-contracts` job (folding `check_reference_conformance.py` into
   `ci/test`), and demoted `render_png.py` / `render_3d.py` to on-demand tools
   in favor of programmatic topology/dimensional/DfAM/kinematic checks.
5. **Active-profile export default:** Supersedes the 2026-12-18 mandatory
   pre-export profile confirmation pause; exports now default directly to the
   active profile (`PRINT_PROFILE` → `.env` → `fdm_standard`) and state which
   profile was used in the delivery summary, pausing only if the user explicitly
   names an unrecognized profile.
6. **Autonomous commit/PR shipping on authorized tasks:** User directive
   (2026-12-19) grants autonomous judgment on splitting, committing, opening,
   and merging routine PRs once verified, reserving manual sign-off for
   publishing new releases, policy/licensing changes, public `build.toml`
   presets, and destructive git actions.

## Compact 3D Previews & Post-PR-#122 Workflow Refinements

*Changed 2026-12-19 (`0.9.1`, operational/tooling refinements from the PR #122 `rc-wheels` retrospective; no policy change).* Added `--compact` (`0.12 mm` / `0.22 rad`) to `render_3d.py` and `preview.py` and promoted compact offline 3D HTML + headless LAN serving (`--bind <LAN_IP>`) in `viewer-and-demos.md` / `view-3d.md` / `docs/viewer.md` so dense assemblies stay under ~2 MB for preview proxies; added concise reminders in `INSTRUCTIONS.md` / `reviewer.md` / `git-and-pr-policy.md` to keep optional `docs/design_plans/` free of constant/file-list mirroring, verify the SemVer bump tier + `CHANGELOG.md` before spawning the reviewer, and invoke `python3 -m flake8` / `python3 -m pytest` (ensuring `gh` is on `PATH` in non-interactive shells).

## `build123d` Default Cutover & `cq_utils.py` Retirement (Wave 6)

*Changed 2026-12-21 (`0.15.0`, Waves 0–6 completion).* Completed the full library migration to lazy-imported native `build123d`, flipped default packaging (`pyproject.toml`), default Docker stage (`docker/Dockerfile`), and public `build.toml` presets to `build123d`, retired `vibe_cading/cq_utils.py`, expanded zero-CadQuery `ci/test-build123d` to run the entire `tests/` suite via `pytest-xdist`, and refreshed `vibe/INSTRUCTIONS.md`, `vibe/references/cad-pitfalls.md`, `vibe/skills/dfam-fdm/references/stacks/build123d.md`, `README.md`, `CONTRIBUTING.md`, and `docs/` to point to `vibe_cading/_b123d_utils.py` and native `build123d`. Zero-copy `Solid.from_native()` / `Solid.to_cadquery()` interop stays intact for external CadQuery users.

## `design-part.md` Refresh & 3MF-First Export Alignment

*Changed 2026-12-25 (operational/tooling refresh following PRs #124–#157; no policy change).* Refreshed `vibe/workflows/design-part.md` after 33 PRs since `0.8.0` (`0.8.0` → `0.21.3`) to cover library reuse (`engine_api.json` / MCP), multi-part `Assembly` / `AssemblyProtocol`, `vibe_cading/tools/structural_check.py`, `ManufacturingIntent` v1.0 via `export.py --format 3mf --embed-step`, `render_3d.py --compact`, the optional VTK caveat on `render_png.py`, `section_slicer.py`'s `.step` CLI scope, and accurate checkout/MCP/sandbox framing, while echoing PR #157's 3MF-first delivery preference in `vibe/INSTRUCTIONS.md` §5 and `vibe/commands/export.md`.

## DfAM Slicing & Manufacturing Intent Rules (`SI1–SI2`, `vibe/skills/dfam-fdm/references/rules.md`)

*Added 2026-12-28 (non-policy domain DfAM addition, `0.22.1`).* Captured empirical
Bambu P1S PETG print-test feedback on `servo_saver_spmsa370_two_piece_plate.3mf`
in [`vibe/skills/dfam-fdm/references/rules.md`](skills/dfam-fdm/references/rules.md)
(`SI1`–`SI2`) and [`docs/manufacturing-intent.md`](../docs/manufacturing-intent.md):
forbidding `wall_order = "outer_inner"` / `outer_walls_first` on support-free
overhangs and 45° slopes (preferring `inner_outer` + `precise_wall`), forbidding
`scarf_seam` (`"forbid"` + `aligned`/`rear`) on PETG and `< 15 mm` OD cylinders
where external scarf ramps caused pitted bands and torn seams, and noting moderate
PETG overhang fan (~65% vs. 90% over-chilling) plus `archimedeanchords` /
small-area flow compensation for circular/slotted first-layer footprints.

## Ambiguity-Gated Stage 1 → Stage 2 Transition (`vibe/workflows/design-part.md`)

*Changed 2026-12-29 (explicit human policy sign-off).* Tightened Stage 1 →
Stage 2 in [`vibe/workflows/design-part.md`](workflows/design-part.md) (and its
summary lines in [`AGENTS.md`](../AGENTS.md),
[`vibe/INSTRUCTIONS.md`](INSTRUCTIONS.md),
[`docs/agentic-workflow.md`](../docs/agentic-workflow.md),
[`CONTRIBUTING.md`](../CONTRIBUTING.md), and [`README.md`](../README.md)) to
require an explicit task-ambiguity check before starting 3D B-Rep modeling.
Supersedes item 1 of the 2026-12-19 *Streamlined Part-Design Workflow* entry
(which treated the 2D SVG draft as optional without an explicit confirmation
gate).

*Triggering incident:* On an open-ended part request (a 1-stud-thick LEGO
mounting plate for 540/550 motors with a Control+ XL front mounting surface),
the agent drafted an initial 2D SVG and started asking clarifying questions,
then treated a user's partial correction (a revised motor photo plus *"Having
the front patterns only is OK"*) as full Stage 1 sign-off and jumped straight
into Stage 2 (`build123d` scripting, STEP export, DfAM/structural loops) without
ever getting confirmation on an updated 2D layout — even though the 540/550
Ø13 mm front boss physically overlapped the Control+ XL ±8 mm pin holes.

*Why ambiguity gating rather than a blanket pre-build pause:* Requiring a 2D
draft on every part would reintroduce unnecessary friction on unambiguous
requests, library primitives, and follow-up parameter tweaks. Separating three
Stage 1 paths (tightly specified → jump straight to 3D; obvious shape with
missing scalar dimensions → ask ≤ 1–3 questions only; open-ended/non-obvious
layout or conflicting constraints → confirm an annotated 2D SVG first), treating
partial corrections as Stage 1 updates rather than implicit sign-off, and
classifying user-visible geometric conflicts as Stage 1 layout trade-offs (not
silent Stage 2 engineering details) keeps simple builds fast while preventing
premature 3D modeling on open designs.

## Python 3MF Exports & Slicing Guidance in `ManufacturingIntent`

*Added 2026-12-30 (operational/tooling refinement; no policy change).* Tightened
[`vibe/workflows/design-part.md`](workflows/design-part.md) (Stage 3),
[`vibe/INSTRUCTIONS.md`](INSTRUCTIONS.md) (§5),
[`vibe/commands/export.md`](commands/export.md), and
[`docs/manufacturing-intent.md`](../docs/manufacturing-intent.md) to make two
export invariants explicit: (1) direct Python `export_3mf()`,
`Solid.export_3mf()`, and `Assembly.export_3mf()` calls default silently to
`intent=None` (unlike `export.py` / `design_build.py`), so custom Python exports
must always synthesize and pass `intent=` via
`vibe_cading.design.intent.synthesize_intent()` and verify
`extract_intent_from_3mf()` is non-null on every exported `.3mf`; and (2) any
part- or body-specific slicing, structural, orientation, or tolerance guidance
the agent determines or recommends must be encoded directly in
`ManufacturingIntent` rather than stated only in chat prose.

*Triggering incident:* While building a custom 4-part 540/550 LEGO motor mount
and couplers kit via a standalone Python script calling
`export_3mf(..., embed_step=True)` and
`Assembly.export_3mf(..., embed_step=True)`, the agent omitted `intent=`
completely — leaving all 5 exported `.3mf` files without
`Metadata/manufacturing_intent.json` — while stating concrete part- and
body-specific slicing recommendations (6–8 concentric wall loops / 100% solid on
couplers, 4 walls + 25% gyroid on plates, `wall_order="inner_outer"`,
`scarf_seam="forbid"`, locked inverted orientation on the front nose, modeled
elephant-foot relief, and baked-in PETG clearances) only in chat prose until the
user asked whether they had been added to metadata. Providing a concise runnable
Python pattern in `vibe/commands/export.md` closes the friction gap without
bloating the always-loaded cold-start instructions.

## Material-Class Starting-Point Profiles in `material-selection` (`MAT7` / `MC4`)

*Changed 2026-12-30 (Issue #57, `0.24.5`, non-policy domain skill update).*
Updated [`vibe/skills/material-selection/SKILL.md`](skills/material-selection/SKILL.md),
[`references/materials.md`](skills/material-selection/references/materials.md) (`MAT7`),
and [`references/verification.md`](skills/material-selection/references/verification.md)
(`MC4`) to map PLA (`pla` / `fdm_standard`), PETG (`petg`), ABS/ASA (`abs_asa`),
flexible TPU 85A–95A (`tpu_95a`), and semi-rigid TPU ~72D (`tpu_72d`) to the
newly shipped single-underscore material-class starting-point keys in
`vibe_cading/print_profiles.json` while keeping PA / PA-GF as user-calibrated
(no shipped key). Preserved the calibration caveat — per-machine
`<machine>__<material>[__<brand>]` profiles belong in user/community overrides
(`local/print_profiles_user.json`) rather than fabricated engine defaults, and
bulk ABS/ASA large-span shrinkage belongs in slicer XY scaling.

## Default `manufacturing_intent()` on New Printable Models

*Changed 2026-12-31 (user directive).* Updated [`vibe/INSTRUCTIONS.md`](INSTRUCTIONS.md)
§5 (`Component API & Tolerances`), [`vibe/workflows/design-part.md`](workflows/design-part.md)
Stages 1–2, [`vibe/commands/export.md`](commands/export.md), and
[`docs/manufacturing-intent.md`](../docs/manufacturing-intent.md) so every new
printable model class declares `manufacturing_intent(self) -> ManufacturingIntent`
(`vibe_cading.design.protocol.ManufacturingIntentProtocol`) by default.
`export.py` and `design_build.py` embed the hook automatically for the exported
class; multi-part kit classes declare their own kit-level hook aggregating
component hooks via `get_manufacturing_intent(instance)` (transforming spatial
selectors, axes, and load vectors by each part's placement, or using
`BodySelector`), while custom Python export scripts pass `intent=` directly.
Agents derive engineering/slicer rules silently and, unless the user asked to
build right away, ask the user in Stage 1 (within the 1–3 question budget) only
when unclear service facts (load duty, heat/outdoor exposure, or mating
expectations) would materially change the part or material (falling back to
conservative defaults in non-interactive runs).

*Triggering incident:* When adding the INJORA INJS2065 servo mount and 3-lobe
servo saver (`#180`), the standalone `ShaftCrown` and `ShaftBody` `.3mf` exports
and initial combined plate omitted the `0.10 mm` `fine_layers` constraint
because none of the servo classes declared `manufacturing_intent()`. Declaring
`manufacturing_intent()` on new printable model classes by default ensures
single-class CLI exports embed accurate feature and layer-height constraints
automatically and gives multi-part kits/plates a single source of truth to
compose from.

## Primary-Source COTS Dimensions

*Added 2026-12-31 (user directive).* Added the primary-source COTS verification
invariant to [`vibe/INSTRUCTIONS.md`](INSTRUCTIONS.md) §3,
[`vibe/workflows/design-part.md`](workflows/design-part.md) Stage 1, and
`vibe/agents/reviewer.md` Lens 3 (now
[`vibe/lenses/cad-and-mechanisms.md`](lenses/cad-and-mechanisms.md)): for
third-party hardware interfaces, the mating identity (which fastener
thread/head, bearing, or spline a device uses) and any non-standard mating
dimension (spline OD, shaft/boss OD, hole pitch) must cite a primary source
(user calipers or explicit specification, official drawing/STEP, or scaled
photo measurement) — never an unverified web-search summary or a self-authored
reference solid (once established, standard designations take nominal
dimensions from published standards or library tables). Any unverified mating
interface must be flagged explicitly rather than frozen into a brief, 2D
schematic, or reference solid.

*Triggering incident:* During physical fit testing of the `#180` INJORA
`INJS2065` servo mount and 3-lobe servo saver (geometry fix tracked separately
from this instruction-graph PR), a web-search summary had conflated the servo's
M2 mounting and linkage screws with its center horn screw. That unverified "M2"
assumption was frozen into both the implementation spec and the self-authored
`Injs2065Servo` reference solid, producing a `Ø 2.40 mm` (`R = 1.20 mm`) crown
screw bore. Scaled pixel measurement of INJORA's official top drawing and
"In the Box" hardware photo plus user calipers later proved the center horn
screw is M3 (`Ø 3.00 mm` thread).

## Fastener Bores and No Blind Press-Fit Extrapolation (`F4`)

*Added 2026-12-31 (user directive).* Added rule `F4` to
[`vibe/skills/dfam-fdm/references/rules.md`](skills/dfam-fdm/references/rules.md)
(with matching updates in [`SKILL.md`](skills/dfam-fdm/SKILL.md),
[`verification.md`](skills/dfam-fdm/references/verification.md) `C6`,
[`build123d.md`](skills/dfam-fdm/references/stacks/build123d.md),
[`cadquery.md`](skills/dfam-fdm/references/stacks/cadquery.md),
[`vibe/workflows/design-part.md`](workflows/design-part.md) Stage 2, and
`vibe/agents/reviewer.md` Lens 3 — now
[`vibe/lenses/cad-and-mechanisms.md`](lenses/cad-and-mechanisms.md)): fastener
clearance bores must come from standard size tables + `resolve_profile(profile)`
(`METRIC_SIZES` / `IMPERIAL_SIZES` or standard screw/hole primitives, never
bare magic floats), and new metal-to-plastic press-fit or
self-tapping/self-broaching bores must either be sized from primary-source or
standard hardware OD plus the `press` grade of a profile user-calibrated on the
target printer and material (not an uncalibrated shipped starting-point
profile), or ship a compact, labeled multi-bore fit-test coupon alongside the
nominal part (self-tapping screw pilot holes continue to require a test coupon
per `H3`).

*Triggering incident:* In the same `#180` INJORA `INJS2065` `ShaftCrown` build
(geometry fix tracked separately), the center screw bore used bare literal
radii instead of `METRIC_SIZES` + `resolve_profile(profile)`, and the smooth
self-tapping 25T spline bore copied SG90's uncompensated `-0.20 mm` offset
(`Ø 4.80 → Ø 4.60 mm`) onto a `Ø 5.90 mm` nominal / `Ø 5.93 mm`
caliper-measured hardened stainless-steel spline (`Ø 5.70 mm` CAD /
`R = 2.85 mm`) without user-calibrated profile sizing or a fit-test coupon.
Under PETG small-hole shrinkage, the printed bore came out undersized and could
not be pressed onto the steel spline.

## Lens-Based Pre-PR Verification (Retiring `vibe/agents/reviewer.md` Persona & Seat Framing)

*Changed 2026-12-31 (maintainer direction; human sign-off before merge).* Retired
the sole remaining shipped persona (`vibe/agents/reviewer.md` and `vibe/agents/`)
and residual "seat" / persona terminology across [`AGENTS.md`](../AGENTS.md),
[`vibe/INSTRUCTIONS.md`](INSTRUCTIONS.md),
[`docs/agentic-workflow.md`](../docs/agentic-workflow.md),
[`CONTRIBUTING.md`](../CONTRIBUTING.md),
[`vibe/references/git-and-pr-policy.md`](references/git-and-pr-policy.md), and
[`docs/releasing.md`](../docs/releasing.md), replacing them with a modular
[`vibe/lenses/`](lenses/) directory: a shared fresh-context review protocol
([`vibe/lenses/README.md`](lenses/README.md)) plus four composable verification
lenses ([`correctness.md`](lenses/correctness.md),
[`contracts-and-architecture.md`](lenses/contracts-and-architecture.md),
[`cad-and-mechanisms.md`](lenses/cad-and-mechanisms.md), and
[`instruction-graph.md`](lenses/instruction-graph.md)).

*Why lenses instead of a reviewer persona:* After retiring the 4-role split on
2026-12-15, `vibe/agents/reviewer.md` was already organized internally around
four triggerable verification lenses — keeping the `# Agent: Independent Reviewer`
persona wrapper and "seat" phrasing added role-play framing without adding
rigor. Splitting the shared fresh-context protocol from modular lens files lets
a review load only the exact verification criteria triggered by the diff (still
defaulting to 1 fresh-context pass composing applicable lenses on small/medium
diffs, while favoring parallel per-lens fan-out on large or multi-domain PRs —
validated by pre-merge shadow runs on PR #178 and PR #180 where isolated
`cad-and-mechanisms` fan-out cut wall time roughly in half and surfaced deeper
`structural_check.py` / mechanism findings that a single composed pass skipped),
while preserving every invariant: `strong`-tier routing, primary-sources-only
isolation, read-only empirical verification, fresh-on-retry after `BLOCK`, and
unchanged [`vibe/workflows/design-part.md`](workflows/design-part.md) and
[`vibe/skills/`](skills/).
