# Policy Brief: Permissive License Transition (`AGPL-3.0-or-later` → Permissive)
<!-- Filename: 2026-12-18-permissive-license-transition_design.md  (tracked in git under docs/design_plans/) -->

## Meta
- **Date**: 2026-12-18
- **Track**: Policy-Level Change (Licensing) — **Explicit Human Policy Sign-off Required**
- **Current status**: Human Policy Gate signed off (`Apache-2.0`, root `NOTICE`, compact `# SPDX-License-Identifier: Apache-2.0` headers, CLA retired, sole-owner identity confirmed, orphan `origin/cla-signatures` approved for deletion). Mechanical transition executed on PR #117 (`0.7.0`); awaiting fresh-context review and explicit human merge sign-off.
- **Prerequisite check**: Sole-owner authorship audit verified on `HEAD` (`aea6456` / `f4b7fd5`).

---

## Objective
Transition `vibe-cading` from `AGPL-3.0-or-later` to a permissive open-source license so creators and the companion Platform feel legally safe importing Core SDK primitives, protocols, cutters, and engineering skills into closed-source/hidden-source Designs, while reducing contributor friction.

---

## 1. Verified Clean-Slate Contributor Audit (Zero External Blocker)

Audited on `main` (`aea6456`) via `git log --format="%an <%ae>" | sort -u`, `git log main --author="RSon130\|xing-cqkd"`, and `git blame --line-porcelain`:

| Author | Commit(s) on `main` | Files touched | Surviving lines on `HEAD` |
|---|---|---|---|
| `madMarcus` / `madMarx` (`fa-mc`) | Project owner | Entire repo | Owner |
| `github-actions[bot]` | Bot commits | Automated | N/A |
| `Your Name <user@example.com>` | March–May 2026 local git config commits (`3ac1ef4`–`f586c62`, `fa-mc` repo owner) | Historical | Owner (confirmed `fa-mc`) |
| `RSon130` | `e96419e` (2026-03-14) — *Update devcontainer.json* | `.devcontainer/devcontainer.json` (2 lines) | **0** (file deleted in PR #102) |
| `xing-cqkd` | `93d5670` (2026-06-07) — *ADD lib to container for passthrough link opening* | `tools/init-agy-runtime.sh`, `tools/init_agy_runtime.py`, `tools/view.py` (deleted in PRs #102/#114), `.devcontainer/Dockerfile` (renamed to `docker/Dockerfile` in PR #82; sole remaining unused `xdg-utils \` line removed in PR #117), plus 6 doc files | **0** across all tracked files on PR #117 `HEAD` (0 on all 6 remaining docs and 0 in `docker/Dockerfile` after removing unused `xdg-utils \`) |

**CLA status:** `signatures/version1/cla.json` records `fa-mc`; `signatures/version2/cla.json` on `main` is empty (`[]`); orphan branch `origin/cla-signatures` exists at `922d68eec3b8dcf191a1ffd8b87eba82760c57ef` (records `fa-mc` only). Exhaustive `git blame` across all tracked files on PR #117 `HEAD` confirms **0 surviving external-contributor lines** (and `Your Name <user@example.com>` commits `3ac1ef4`–`f586c62` were confirmed exclusively the repository owner `fa-mc`).

**Conclusion:** Relicensing `vibe-cading` does **not** require re-contacting external contributors. *(Historical git commits remain published under their original terms, and prior PyPI releases `<= 0.6.1` remain `AGPL-3.0-or-later`; the transition applies going forward from the signed-off release commit.)*

---

## 2. License Option Comparison & Recommendation

| Criterion | **Apache-2.0 (Recommended)** | **MIT** |
|---|---|---|
| Safe for closed-source/hidden-source Platform Designs importing Core | Yes | Yes |
| Explicit patent grant & defensive termination clause | **Yes (§3)** — important for mechanical/CAD libraries & commercial adoption | No explicit patent grant |
| Built-in inbound = outbound contributor license | **Yes (§5)** — lets us cleanly retire `CLA.md`, `signatures/`, and the broken `.github/workflows/cla.yml` (`pull_request_target` `startup_failure` in `TODO.md`) | Implicit/convention only; still widely used without CLA |
| `NOTICE` & modification disclosure | Lightweight (`LICENSE` + optional `NOTICE`) | Ultra-minimal (`LICENSE` only) |
| Compact SPDX header compatibility | `# SPDX-License-Identifier: Apache-2.0` | `# SPDX-License-Identifier: MIT` |
| Ecosystem alignment | Matches OpenCASCADE/CadQuery/build123d-friendly corporate adoption | Matches many small Python libraries |

**Recommendation:** **Apache-2.0** with **retiring `CLA.md` / `cla.yml`** (and removing `CLAAssistant` from GitHub ruleset `17812480`, which also fixes the `TODO.md` `pull_request_target` `startup_failure` permanently) and adopting the single-line header `# SPDX-License-Identifier: Apache-2.0`.

*(Note on `pyproject.toml` dependencies: `cadquery` is Apache-2.0 and `build123d` is Apache-2.0; OpenCASCADE/OCCT is LGPL-2.1 with OCCT exception. Verify transitive dependency licenses once when cutting the first permissive release.)*

---

## 3. Complete Blast-Radius Inventory (To Execute Only After Human Sign-Off)

Exact live inventory measured on `HEAD` (`aea6456`):

### A. License, Packaging & Governance Files
1. `LICENSE` — replace full AGPLv3 text with chosen license text (Apache-2.0 or MIT).
2. `LICENSE-FAQ.md` — rewrite from AGPLv3/SaaS-loophole FAQ to plain-language permissive FAQ (commercial use, closed-source Designs, printing output, patent grant if Apache-2.0, retiring commercial dual-license requirement).
3. `pyproject.toml` — update `license = "AGPL-3.0-or-later"` → `"Apache-2.0"` (or `"MIT"`), update `description` if desired (`CadQuery` → backend-neutral).
4. `README.md` — update AGPLv3 badge (line 9) and `## License` section (lines 217–223, remove dual-licensing sales line or clarify permissive terms).
5. `CONTRIBUTING.md` — update §1 *License & CLA* (lines 11–21) and header guidance (lines 113, 176).
6. `CLA.md`, `signatures/`, `.github/workflows/cla.yml` — retire/delete if CLA is dropped under Apache-2.0 (keep `origin/cla-signatures` archived or explicitly delete after separate confirmation; **GitHub ruleset `17812480` must drop the required `CLAAssistant` status check before/when `cla.yml` is removed**).
7. `.github/workflows/ci.yml` — rename steps `Check AGPLv3 license headers` (line 55) and comment (line 147) to SPDX license headers.
8. `hatch_build.py` — update lines 19–34 header template emitted into generated `vibe_cading/__commit__.py`.
9. `build.py` — keep calling `vibe_cading/tools/check_license_headers.py` (line 136); update comment text if AGPL-specific.
10. `vibe/INSTRUCTIONS.md` (line 155), `vibe/agents/reviewer.md` (line 34), `vibe/INSTRUCTIONS-lineage.md` (append dated provenance entry).
11. `TODO.md` — close the `CLA Assistant` `startup_failure` entry (line 145) and `Commercial / Dual-Licensing Setup` entry (line 166) once executed.

### B. Header Gate & Code/Doc References
12. `vibe_cading/tools/check_license_headers.py` — update `HEADER_SNIPPET` and messages from `"vibe-cading is free software: you can redistribute it and/or modify"` / `AGPLv3` to `"SPDX-License-Identifier: Apache-2.0"` (or `MIT`).
13. `vibe_cading/cq_utils.py` (line 50) — update `"(with the AGPL header)"` comment.
14. `vibe_cading/mcp/__main__.py` (line 35) — update `AGPL §13 posture` docstring note.
15. `tests/mcp/test_tools.py` (lines 276–293, Test #14) — update AGPL header assertion snippet & comments.
16. `tests/test_technic_beam_perp.py` (lines 436–444, Test 13) — update `"GNU Affero General Public License"` assertion & test name.
17. `tests/tools/test_calibrate.py` (line 7) — check/refresh comment referencing `tools/check_license_headers.py`.

### C. Bulk Python Header Replacement (**202 tracked `.py` files**)
Exact breakdown from `git ls-files '*.py' | xargs grep -l "GNU Affero General Public License"`:
- `vibe_cading/`: **141** tracked files (plus 4 empty `__init__.py` exempt; generated `vibe_cading/__commit__.py` handled by `hatch_build.py`)
- `tests/`: **46** tracked files
- `experiments/`: **9** tracked files
- `examples/`: **4** tracked files (`gear_from_iso.py`, `lego_technic_beam.py`, `screw_cutter.py`, `snap_fit_hook.py`)
- `parts/`: **1** tracked file
- `hatch_build.py`: **1** tracked file

*(Total: `141 + 46 + 9 + 4 + 1 + 1 = 202` tracked Python files carrying the AGPLv3 header block; mechanical swap replaces lines 1–14 cleanly with the chosen single-line `# SPDX-License-Identifier: ...` header.)*

*(Note: historical briefs under `docs/design_plans/` and `CHANGELOG.md` are frozen history and should NOT be rewritten.)*

---

## 4. Execution Sequence (Once Signed Off)
1. **Owner pre-step (GitHub Settings):** If retiring CLA, remove `CLAAssistant` from required status checks on ruleset `17812480` first so the transition PR is not blocked.
2. **Mechanical PR (major/minor bump — recommend `0.7.0` or `1.0.0` alongside contract milestones):** Update items A–C on one clean branch/PR, leave `docs/design_plans/` and `CHANGELOG.md` historical entries intact, add `CHANGELOG.md` release entry documenting the license transition.
3. **Verify:**
   - `python3 vibe_cading/tools/check_license_headers.py` (passes on all non-empty files; add positive control failing a synthetic headerless copy in `tmp/`),
   - `git ls-files '*.py' | xargs grep -l "GNU Affero General Public License"` returns empty (0 hits),
   - `flake8 .`, `check_doc_links.py`, `pytest tests/ -n auto`, `python3 build.py --check-topology`, `test-build123d`.
4. **Fresh-context Independent Review + Explicit Human Merge Sign-Off** (policy/licensing changes are excluded from autonomous merge per `vibe/INSTRUCTIONS.md` §3 & §5).

---

## 5. Human Policy Gate — Decisions Needed Before Execution

Please confirm all four items before any tracked license file is edited:
1. **License choice:** `Apache-2.0` *(recommended)* or `MIT`?
2. **Identity confirmation:** Confirm `Your Name <user@example.com>` commits (March–May 2026, `3ac1ef4`–`f586c62`) belong solely to the repo owner (`fa-mc`).
3. **CLA retirement:** Retire `CLA.md`, `signatures/`, `.github/workflows/cla.yml`, and the ruleset `17812480` `CLAAssistant` requirement? (Keep or delete orphan `origin/cla-signatures`?)
4. **Header format:** Compact single-line `# SPDX-License-Identifier: Apache-2.0` *(recommended)* or full multi-line copyright + license notice?

*(Also confirm whether to keep `licensing@vibe-cading.com` anywhere or drop commercial dual-licensing text entirely.)*

---

## Sign-Off
- [x] **Human Policy Gate** — decisions 1–4 confirmed (`Apache-2.0`, root `NOTICE`, `# SPDX-License-Identifier: Apache-2.0`, sole owner `fa-mc` / `Marcus Chen`, retire CLA & delete orphan `origin/cla-signatures`, drop commercial dual-licensing text)
- [ ] **Mechanical Swap PR** executed & CI green
- [ ] **Independent Reviewer** fresh-context verdict recorded on PR
- [ ] **Human Merge Sign-Off** (licensing policy change)
