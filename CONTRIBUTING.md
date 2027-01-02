# Contributing to vibe-cading

Welcome! `vibe-cading` is an open-source Python Code-CAD engine and engineering-skills toolkit **built for AI agents**, with a backend-agnostic public geometry boundary (`vibe_cading.geometry.Solid` over OpenCASCADE) powered natively by [`build123d`](https://github.com/gumyr/build123d).

The primary goal is a robust, generic Code-CAD toolkit for mechanical design (fasteners, joints, enclosures), with practical examples showing how to interface domain-specific ecosystems like **RC (radio-controlled) components** and **Lego Technic**.

This project is built using an **AI-first, Agentic Workflow**. Please skim the design principles, the AI workflow, and §6 *Project Conventions That Will Fail Your PR* before opening one.

---

## 📜 1. License

`vibe-cading` is licensed under **[Apache-2.0](LICENSE)** (with attribution in [NOTICE](NOTICE)). For a plain-language guide to what that means in practice (printing parts, commercial use, closed-source designs, forking, and contributing), see [LICENSE-FAQ.md](LICENSE-FAQ.md).

**Contributions (No CLA Required).** Under Apache-2.0 Section 5 (*Submission of Contributions*), any contribution intentionally submitted via pull request is licensed under Apache-2.0 with no separate Contributor License Agreement required. You retain copyright on your work.

**SPDX license header.** Every new `.py` file under [`vibe_cading/`](vibe_cading/) (including [`vibe_cading/tools/`](vibe_cading/tools/)) or [`examples/`](examples/) must carry `# SPDX-License-Identifier: Apache-2.0` near the top of the file (line 1, or line 2 after a `#!/usr/bin/env python3` shebang). Empty `__init__.py` files are exempt; [`parts/`](parts/) is optional and not enforced by CI. This is enforced by [`vibe_cading/tools/check_license_headers.py`](vibe_cading/tools/check_license_headers.py) in `ci/lint`.

---

## 💬 2. Where to Discuss

- **Bug reports & feature requests:** [GitHub Issues](https://github.com/fa-mc/vibe-cading/issues)
- **Design discussion / open-ended questions:** [GitHub Discussions](https://github.com/fa-mc/vibe-cading/discussions) (if enabled) or open an issue tagged `discussion`.

For non-trivial geometry changes, please open an issue first describing the use case — the upfront design analysis is usually the long pole, and we'd rather collaborate on the brief than rework a PR.

---

## 🛠️ 3. Dev Setup

The repo ships a multi-stage Docker environment ([`docker/Dockerfile`](docker/Dockerfile) + [`docker/compose.yaml`](docker/compose.yaml)) with Python 3.11 + `gh` — defaulting to the zero-CadQuery `build123d` stage (`build123d==0.12.0`), plus an opt-in `cadquery` stage (`docker build --target cadquery -f docker/Dockerfile -t vibe-cading:cadquery .`) when you also need VTK PNG rendering (`render_png.py`) or legacy CadQuery interop. You can also develop directly against a local Python 3.11+ environment (see [README.md > Quick start](README.md#quick-start)).

**Clone and start the container:**

```bash
git clone https://github.com/fa-mc/vibe-cading.git
cd vibe-cading
docker compose -f docker/compose.yaml up -d --build
docker compose -f docker/compose.yaml exec dev bash
```

Compose mounts the checkout directly at `/workspaces/vibe-cading` (overridable via `VIBE_WORKDIR` in `docker/.env` or the environment). If running multiple checkouts concurrently, give each its own `VIBE_PROJECT`.

**On native Linux**, if your (non-root) host user is not UID 1000, build with `USER_UID=$(id -u) USER_GID=$(id -g) docker compose -f docker/compose.yaml up -d --build` so bind-mounted files keep the right owner. Don't pass `USER_UID=0` — the image builds a non-root user and that combination fails. `--build` matters: a bare `up -d` reuses the existing image tag and silently ignores changed UID args. On **macOS**, and on **Windows** with the clone on an NTFS drive, leave these alone — Docker Desktop maps ownership for you. On **WSL2 with the clone inside the Linux filesystem**, the bind mount is real ext4, so treat it like native Linux.

Inside a container session, `git` may report `detected dubious ownership` on a UID mismatch — fix with `git config --global --add safe.directory <path>` — and `gh` / agent credentials may need wiring in. Note that the container's home directory is **not** persisted across `down` or `up -d --build`; only the repo bind mount survives.

**First-clone checklist:**

1. **Initialize the workspace.** From inside your AI agent host: *"please initialize the project"* (or manually per [vibe/INSTRUCTIONS.md](vibe/INSTRUCTIONS.md) §5 *Workspace Init*). This creates `tmp/`, copies `print_profiles.json.example` → `local/print_profiles_user.json` (if missing), and copies `.env.example` → `.env` (if missing).
2. **Calibrate your printer + filament.** Print [`ProfileCalibrationGauge`](vibe_cading/mechanical/calibration/profile_calibration_gauge.py) (optionally fused with `TechnicAxleFitGauge` via `gauges=("m3", "lego_axle")`) and run `python3 vibe_cading/tools/calibrate.py` — the calibrated values land in your gitignored `local/print_profiles_user.json` and can be chosen globally via `PRINT_PROFILE` or per build via `profile = "..."` in `local/presets.toml`. Full procedure in [docs/print-tolerances.md](docs/print-tolerances.md).
3. **Try an example.** `python3 examples/lego_technic_beam.py` writes a STEP file under `examples/build/` — confirms your environment works end-to-end.

**Local dev loop:**

```bash
python3 vibe_cading/tools/render_3d.py  <module.path.ClassName>          # zero-server 3D HTML/GLB (works without VTK)
python3 vibe_cading/tools/render_png.py <module.path.ClassName> --sheet  # shaded 4-view PNG (requires optional VTK / --target cadquery)
python3 vibe_cading/tools/export.py --list                               # list public + local presets
python3 vibe_cading/tools/export.py --preset technic_beam_5stud --format 3mf
python -m pytest tests/ -v                                               # unit + topology + smoke tests
python vibe_cading/tools/check_no_main_blocks.py                         # CI-enforced lint
flake8 .                                                                 # CI-enforced lint
```

Run these locally before opening a PR — they mirror the CI gates (§8).

---

## 🏗️ 4. Core Design Principles

We hold the codebase to a high standard of structural quality and mathematical rigor.

- **Fundamental Geometry over Hacky Patches:** No arbitrary translations, clipping boxes, or brute-force boolean intersections to "make it look right" for one parameter set. Anchor geometry to logical origins (e.g. center a gear on `(0, 0, 0)`) and scale cleanly via parameters.
- **No Magic Numbers:** Derive dimensions from fundamental parameters (`self.length = holes * 8.0`) or import from centralized constants ([`vibe_cading.lego.constants`](vibe_cading/lego/constants.py)).
- **The 8 mm Technic Standard:** All Lego-compatible models align with the 8 mm stud grid. Use standard values for Technic pin holes (4.8 mm), axles (4.78 mm solid / 4.80 mm hole tip-to-tip), and beam thickness (7.8 mm). See [docs/lego-technic.md](docs/lego-technic.md).
- **Generic Tooling:** Shared internal `build123d` helpers (`require_build123d`, `rounded_box_b123d`, `axle_cross_section_b123d`, `engraved_labels_b123d`) live in [`vibe_cading/_b123d_utils.py`](vibe_cading/_b123d_utils.py) while backend-neutral public geometry lives in [`vibe_cading/geometry/`](vibe_cading/geometry/) — avoid copy-pasting across models.
- **Tolerances via Profiles, Not Magic Floats:** Never hardcode a clearance like `+ 0.2` in a boolean cut. Accept `profile: ProfileSpec = None` and resolve it with `vibe_cading.print_settings.resolve_profile(profile)`. See [docs/print-tolerances.md](docs/print-tolerances.md).
- **All units in millimeters (mm).**

---

## 🤖 5. The Agentic AI Workflow

We separate **end-user part design** from **repository development**:

- **Designing a 3D part for a user ([`vibe/workflows/design-part.md`](vibe/workflows/design-part.md))** — ambiguity-gated plain-language intent alignment (jump straight to 3D when tightly specified; confirm a quick annotated 2D SVG layout before 3D modeling when open-ended or non-obvious), followed by autonomous design and build using the domain skills under [`vibe/skills/`](vibe/skills/), delivering under the active tolerance profile with a brief assumptions summary.
- **Developing `vibe-cading` ([`vibe/INSTRUCTIONS.md`](vibe/INSTRUCTIONS.md))** — the main session handles design, code, and validation directly in an isolated `.worktrees/<slug>` worktree without mandatory design briefs or persona/role walls.
- **Pre-PR Fresh-Context Lens Review ([`vibe/lenses/`](vibe/lenses/))** — composable verification lenses (`correctness`, `contracts-and-architecture`, `cad-and-mechanisms`, `instruction-graph`; `strong` tier) run in a fresh context against local `git diff main` *before* opening a PR on non-trivial code, shared API/contract changes, complex CAD mechanisms, or instruction-graph edits (1 composed pass by default, optional per-lens fan-out on high-risk PRs; skipped on trivial fixes; no separate post-PR review pass).
- **Ad-Hoc Delegation (`cheap` / `mid` / `strong`)** — optional helpers for noisy scans, STEP digests, or parallel mechanical edits.

Human sign-off is reserved for project policy, licensing, releases, public `build.toml` preset registrations, and destructive git actions; routine PRs merge autonomously once CI is green ([vibe/references/git-and-pr-policy.md](vibe/references/git-and-pr-policy.md)).

Every AI host enters through the universal [`AGENTS.md`](AGENTS.md) at the repo root — no host-specific wrappers or runtime scaffolders are required. See [docs/agentic-workflow.md](docs/agentic-workflow.md) for the workflow overview.

*Canonical workflow, review-lens, reference, command, and skill sources are tracked under [`vibe/workflows/`](vibe/workflows/), [`vibe/lenses/`](vibe/lenses/), [`vibe/references/`](vibe/references/), [`vibe/commands/`](vibe/commands/), and [`vibe/skills/`](vibe/skills/).*

---

## ⚠️ 6. Project Conventions That Will Fail Your PR

These rules are CI-enforced or workflow-required. Skim them before submitting.

- **Apache-2.0 SPDX header on new `.py` files** in `vibe_cading/` (including `vibe_cading/tools/`) and `examples/` (`# SPDX-License-Identifier: Apache-2.0`). Empty `__init__.py` exempt; `parts/` is optional and not CI-enforced. Enforced via `vibe_cading/tools/check_license_headers.py` in `ci/lint`.
- **No `if __name__ == "__main__":` blocks under `vibe_cading/` (excluding `vibe_cading/tools/`) or `parts/`.** Model class files are pure class definitions; use [`vibe_cading/tools/render_png.py`](vibe_cading/tools/render_png.py) or [`vibe_cading/tools/render_3d.py`](vibe_cading/tools/render_3d.py) to preview models instead. CI-enforced via AST walker [`vibe_cading/tools/check_no_main_blocks.py`](vibe_cading/tools/check_no_main_blocks.py) + grep belt-and-braces.
- **No `ocp_vscode` imports under `vibe_cading/` or `parts/`.** CI-enforced.
- **Public `build.toml` preset registration is explicit.** Root [`build.toml`](build.toml) is a curated public example preset registry (personal presets live in gitignored `local/presets.toml`). Never auto-add a `[presets.<id>]` entry to `build.toml` — propose it in your PR description and let the maintainer confirm before committing.
- **`tmp/` for scratch.** All ad-hoc debug scripts, parameter sweeps, gauge probes, and one-off STEP exports live in `tmp/` (gitignored). Never commit them.
- **No inline-code-in-shell.** `python3 -c '<embedded body>'` and `bash -c '<embedded body>'` are disallowed — write a file in `tmp/` first. Quoting bugs and silently-truncated logic are a reliable failure mode.

---

## 🔬 7. Validation Tools

Before opening a PR, validate locally:

| Tool | When to use |
|---|---|
| `python3 vibe_cading/tools/render_png.py <module.path.ClassName> --sheet` | Render a headless 4-view Phong-shaded PNG contact sheet (`iso_ne`, `iso_sw`, `top`, `front`; requires optional VTK / `--target cadquery`). Supports `--demo`, `--assembly`, and `--explode`. |
| `python3 vibe_cading/tools/render_3d.py <module.path.ClassName>` | Generate a zero-server offline 3D WebGL `.html` viewer and/or binary `.glb` (`--format html\|glb\|both`). Supports `--demo`, `--assembly`, `--explode`, `--compact`, and `--export PATH.step` ([docs/viewer.md](docs/viewer.md)). |
| `python3 vibe_cading/tools/dfam_check.py <module.path.ClassName>` | Run automated DfAM-FDM B-Rep printability checks (topology, overhangs, bridges, wall/hole minimums, layer alignment, floating islands). |
| `python3 vibe_cading/tools/design_build.py --design <module.path.ClassName> --out <dir>` | Offline sandbox-ready B-Rep build runner emitting deterministic `manifest.json` (`1.0`) + `.3mf`/`.stl`/`.glb`/`.step` (supports `--describe`, `--embed-step`, `--intent-sidecar`, `--strict-profile`, `--no-user-profiles`, `--allow-legacy`, `@/path/file.json`). |
| `python3 vibe_cading/tools/preview.py <module.path.ClassName>` | Generate orthographic hidden-line SVGs (or wrap `--format sheet\|png\|html\|glb`) to visually validate orientation and dimensions against drawings. |
| `python3 vibe_cading/tools/section_slicer.py` | Slice a part along an axis to verify internal features (blind holes, snap rings, counterbores) that external views can't show. |
| `python3 vibe_cading/tools/boolean_diff.py <reference.step> <module.path.ClassName> --model` | Quantitative volume comparison against a reference STEP file. |
| `python3 vibe_cading/tools/calibrate.py [--press-diameter ...]` | Calibrate your `local/print_profiles_user.json` against `ProfileCalibrationGauge` / `M3FitGauge` / `TechnicAxleFitGauge` (see `--help` for flags). |
| `python3 vibe_cading/tools/export.py --preset <id> [--format step\|stl\|3mf]` | Export a single STEP, STL, or 3MF (with embedded Manufacturing Intent v1.0, `--embed-step`, `--intent-sidecar`) on demand from public `build.toml` / `local/presets.toml` (or pass a dotted class path). |
| `python -m pytest tests/ -v` | Run the unit + smoke test suite. |

---

## ✅ 8. CI Gates

PRs are gated by two workflows. Both run on `pull_request` (read-only token, fork-safe).

**[`.github/workflows/ci.yml`](.github/workflows/ci.yml)** runs on every PR:

1. `flake8 .` — style + import lint (config in [`.flake8`](.flake8)).
2. `py_compile` over `vibe_cading/` (including `vibe_cading/tools/`) and `parts/` — syntax sanity for `.py` files.
3. Apache-2.0 SPDX license header check (`vibe_cading/tools/check_license_headers.py`) over `vibe_cading/` and `examples/` — enforced in `ci/lint`.
4. AST check (`vibe_cading/tools/check_no_main_blocks.py`): no `__main__` blocks under `vibe_cading/` (excluding `vibe_cading/tools/`) or `parts/`.
5. Dead-code AST check (`vibe_cading/tools/check_dead_code.py`): no unreachable statements or unresolved `self` attributes.
6. Grep belt-and-braces for `__main__` blocks under `vibe_cading/` (excluding `vibe_cading/tools/`) or `parts/`.
7. Zero `ocp_vscode` imports under `vibe_cading/` or `parts/`.
8. MCP import isolation (`vibe_cading/tools/check_mcp_import_isolation.py` + grep twin): keeps `mcp` / `vibe_cading.mcp` isolated from library-only consumers.
9. Backend isolation (`vibe_cading/tools/check_backend_isolation.py`): enforces zero `cadquery` / `build123d` imports in core geometry, `vibe_cading/design/`, protocols, `_user_config`, `print_settings`, CLI tools, and MCP; enforces a strict zero-`OCP` / zero-mesh (`OCP`, `trimesh`, `manifold3d`) static AST guard on `vibe_cading/design/`, `vibe_cading/geometry/glb.py`, `vibe_cading/geometry/threemf.py`, `vibe_cading/print_settings.py`, `vibe_cading/lego/constants.py`, `vibe_cading/mechanical/screws/constants.py`, `vibe_cading/mechanical/belts/spec.py`, and `vibe_cading/tools/select_affected_tests.py`; and verifies zero backend/OCCT loading on clean subprocess import.
10. **AST affected-test planner (`ci/plan`) & zero-CadQuery dynamically sharded `build123d` suite (`ci/test-build123d`)** — `vibe_cading/tools/select_affected_tests.py` builds a pure-stdlib AST import graph (PEP 562 `_LAZY_EXPORTS` / `_EXPORTS`-aware plus test string-target scanning) to run only impacted test modules + fast core contract checks on 1–6 dynamic LPT shards (`tests/_sharding.py` + `tests/conftest.py`, `VIBE_EXPECT_NO_CADQUERY=1`) for targeted model PRs, skips test execution on doc/meta-only pushes to `main` (while `ci/lint` still enforces `check_doc_links.py`), and falls back conservatively to the full 6-way suite (including [`tests/test_topology.py`](tests/test_topology.py) and `examples/*.py` smoke tests in shard 0) on core/infra/packaging/workflow edits, deleted Python modules, `workflow_dispatch`, and the daily **09:00 UTC nightly full-suite schedule** (which opens/updates a single deduplicated tracking issue on failure). Aggregated by the stable `ci/test-build123d` status check.
11. **Doc link check** (`vibe_cading/tools/check_doc_links.py`) — validates that relative file links in tracked Markdown docs resolve on disk (skips `docs/design_plans/`).
12. **CadQuery/VTK & Reference conformance (`ci/test`)** — runs on full-suite runs (core/infra, nightly, dispatch) and whenever any affected test carries `@pytest.mark.cadquery_vtk` / `@pytest.mark.mcp_sdk` (or touches an active `reference_contracts.toml` model). Executes `@pytest.mark.cadquery_vtk` tests (`python -m pytest tests/ -m cadquery_vtk -v`, covering CadQuery-interop and headless VTK/OSMesa PNG tests skipped in `ci/test-build123d`) and scores components in [`reference_contracts.toml`](reference_contracts.toml) against reference geometry via `vibe_cading/tools/surface_diff.py` (third-party uncommittable references skip in CI with notice). Any new test gated on `cadquery` or `vtk` **must** carry `@pytest.mark.cadquery_vtk` (enforced by [`tests/test_ci_sharding.py`](tests/test_ci_sharding.py)).
13. **MCP SDK & JSON Schema tests (`ci/test`)** — installs `mcp>=1,<2` (alongside `--no-deps -e .`) and runs `python -m pytest tests/ -m mcp_sdk -v` (covering `test_stdio_smoke.py`, `test_tool_contract_snapshot.py`, and the SDK dispatch tests in `test_errors.py`) plus `tests/design/test_intent.py` with `VIBE_REQUIRE_JSONSCHEMA=1`. Any new test gated on the optional `mcp` SDK **must** carry `@pytest.mark.mcp_sdk` (enforced statically by [`tests/test_ci_sharding.py`](tests/test_ci_sharding.py) and at runtime in `ci/test-build123d` by [`tests/conftest.py`](tests/conftest.py)).

**[`.github/workflows/engine-api.yml`](.github/workflows/engine-api.yml)** runs when `vibe_cading/`, `parts/`, `vibe_cading/tools/engine_api/`, or `vibe_cading/engine_api.json` change:

1. `python3 vibe_cading/tools/gen_engine_api.py --check` — regenerates `vibe_cading/engine_api.json` in memory and exits non-zero if the on-disk file differs.
2. `python3 vibe_cading/tools/validate_engine_api.py` — asserts schema invariants.
3. **`version-bump-guard`** (PR-only) — fails if `vibe_cading/engine_api.json` changed in the PR without bumping `[project].version` in `pyproject.toml`.

If the engine-api gate fails, run `python3 vibe_cading/tools/gen_engine_api.py` locally and commit the diff (see §11).

---

## 🔧 9. Adding a Model

1. **Pick the right home:**
   - **Reusable, project-agnostic library classes** (screws, gears, joints, Lego primitives, Lego adapters, RC building blocks) live under [`vibe_cading/`](vibe_cading/) in an appropriate subpackage.
   - **Project- or vehicle-specific parts** (an ESC mount tied to one chassis) live under [`parts/<vehicle_or_project>/`](parts/).
2. **Define a class** (in `build123d` via lazy `require_build123d` from `vibe_cading._b123d_utils`) with a `.solid` property returning a [`vibe_cading.geometry.Solid`](vibe_cading/geometry/solid.py) (wrapping native backend geometry via `Solid.from_native(...)` at the return boundary), and `.to_cutter(profile: ProfileSpec = None) -> Solid` if it is a cutter producer. Optionally attach a declarative `DESIGN: DesignSpec` ([`vibe_cading/design/`](vibe_cading/design/)) for UI/Platform schema discovery. Use strict type hints on public parameters and add a top-level docstring stating what `(0, 0, 0)` represents.
3. **Add the `# SPDX-License-Identifier: Apache-2.0` header** to your new file.
4. **Validate:** `dfam_check.py`, `render_png.py --sheet` / `render_3d.py`, `section_slicer.py` (if internal features), and profile-driven tolerances.
5. **Regenerate vibe_cading/engine_api.json:** `python3 vibe_cading/tools/gen_engine_api.py` — commit the diff alongside your class.
6. **Optionally propose a public `build.toml` preset** in your PR description (do not auto-add — see §6). Personal presets belong in gitignored `local/presets.toml`.

---

## 🎯 10. Print Tolerances & Calibration

This repo uses a profile-driven tolerance system so the same model bores a working slip fit on every printer. The shipped `vibe_cading/print_profiles.json` is a calibration **starting point**, not a contract — most contributors override at least `slip.radial` for their machine in the gitignored `local/print_profiles_user.json` (shared across linked `.worktrees/<slug>` worktrees; XDG fallback outside a checkout). Set `PRINT_PROFILE=<name>` in `.env` to switch the active profile.

Full calibration workflow, fit-grade taxonomy, and field-level deep-merge semantics: [docs/print-tolerances.md](docs/print-tolerances.md).

---

## 📦 11. Engine API Artifact

[`vibe_cading/engine_api.json`](vibe_cading/engine_api.json) (currently schema `1.4`) is a machine-readable index of every public model class in `vibe_cading/**` and `parts/**` (explicitly excluding `vibe_cading/mcp/`, `vibe_cading/geometry/`, and `vibe_cading/design/`), including constructors, capabilities (`solid`, `cutter`, `male`, `assembly`), static `DESIGN: DesignSpec` metadata, `assembly_members`, auto-inverted/symmetrized `related_classes`, and `mating_plane` hints (via optional module-level `_API_RELATIONS`). Downstream AI agent tooling consumes it to call engine classes deterministically. It is generated, not hand-written, and **must stay in sync with `vibe_cading/**` + `parts/**`**.

**Regenerate after editing any model class:**

    python3 vibe_cading/tools/gen_engine_api.py

That walks the trees with a pure-`ast` extractor (no CadQuery or `build123d` import) and rewrites the file in place. Commit the regenerated artifact alongside your model changes.

**Declaring kit relationships (`_API_RELATIONS`).** Modules may optionally declare a top-level `_API_RELATIONS` constant dict literal keyed by class name with subkeys `"assembly_members"` (authoritative override for assemblies; rejected if non-empty on non-assemblies), `"related_classes"` (auto-symmetrized), and `"mating_plane"` (concise datum string):

    _API_RELATIONS = {
        "MyAssembly": {
            "assembly_members": ["PartA", "PartB"],
            "related_classes": ["AltAssembly"],
            "mating_plane": "Z=0 mating datum (+Z outboard)",
        },
    }

Class references may be canonical FQNs or short names (resolved `same-module -> import_map -> unique catalog short name`) and normalized to canonical FQNs; malformed entries, unknown subkeys, or unresolved/ambiguous references fail extraction loudly with `ValueError`.

**Internal helpers MUST be `_`-prefixed.** The extractor's discovery rule (`_is_discoverable` in [`vibe_cading/tools/engine_api/extractor.py`](vibe_cading/tools/engine_api/extractor.py)) publishes **every** non-underscore top-level class under `vibe_cading/**` and `parts/**` as public, SemVer-relevant surface — it keys on the module-level class *name* and does **not** consult `__all__`. So any internal helper, mixin, or private cutter you don't intend as public API must start with an underscore (e.g. `_HoleMouthSelector`); otherwise it leaks into `engine_api.json`, and a later rename or removal reads as a breaking public-surface change that forces a version bump. Contract types are auto-excluded regardless of name: `typing.Protocol` / `abc.ABC` bases, and any class that declares an `@abstractmethod`.

**Bumping `schema_version`.** The extractor pins `SCHEMA_VERSION` in [`vibe_cading/tools/engine_api/extractor.py`](vibe_cading/tools/engine_api/extractor.py); the validator imports the same constant. Bump it whenever the schema shape changes:

- **Major** (`1.x` → `2.0`) for breaking changes — renaming or removing a field, dropping a class, narrowing a `type` annotation, making an optional param required.
- **Minor** (`1.3` → `1.4`) for additive changes — a new top-level field with a default, a new class, a previously-omitted optional param, a new `constructors[].kind` value.

The validator hard-fails on `schema_version` mismatch so the bump is forced to be intentional.

---

## 🚀 12. Releasing & Versioning

The full release-number policy and cut-a-release workflow live in [docs/releasing.md](docs/releasing.md). In short:

- The package follows **SemVer**. `pyproject.toml` `[project].version` is the single source of truth, re-exported as `vibe_cading.__version__`. While pre-1.0, a **minor** bump signals a breaking public-surface change and a **patch** bump an additive/backward-compatible one.
- **Bump the version in the same PR** that changes the public surface (model class signatures, `geometry/`, `design/`, `protocols.py`, `print_settings`, nominal `constants.py`, `tools/` CLIs, `engine_api.json`, the top-level re-export set). An absent-or-wrong bump is a blocking review finding — same discipline as `schema_version` above.
- `vibe_cading.__commit__` (40-char git SHA, injected by `hatch_build.py`) is **build provenance**, distinct from the version — never hand-edited.
- Releases are cut by tagging `vX.Y.Z` on `main`; PyPI publication stays gated (see [docs/releasing.md](docs/releasing.md)).

---

Thanks for contributing — we look forward to your PRs!
