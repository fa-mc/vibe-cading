# Design: Primary-Checkout `local/` User Config, Layered Preset Registry, On-Demand Export & Topology Gate Migration

## Meta
- **Date**: 2026-12-18
- **Requirements ref**: User directive in session (2026-12-18): consolidate non-secret user config/JSON files under gitignored `<primary_root>/local/`, keep a public example `build.toml` without keeping batch `output/` files, add a personal preset registry (`local/presets.toml`), evaluate Git Gist sync, and retire batch `build.py`.
- **Track**: Large Architectural / Shared-Contract
- **Pre-code independent review**: Required (`vibe/agents/reviewer.md`, `strong` tier)

---

## Objective

Move non-secret per-user configuration (`print_profiles_user.json` and personal model presets `presets.toml`) into a single gitignored `<primary_checkout_root>/local/` directory shared across linked `.worktrees/<slug>` worktrees and Docker bind-mounts, while replacing batch `build.py` + `output/` with a layered declarative preset registry (curated public example `build.toml` + personal `local/presets.toml`), an on-demand backend-neutral exporter CLI (`vibe_cading/tools/export.py`), additive MCP `1.2` preset tools, and pytest-driven multi-backend CI topology testing (`tests/test_topology.py`).

---

## Architecture / Approach

### Approach chosen

Five cohesive, stdlib-first components that preserve every existing backward-compatibility seam while cleanly separating the public OSS library surface from maintainer-local calibrations and presets:

1. **Component 1 — Shared Primary-Checkout User Config (`vibe_cading/_user_config.py`, `print_settings.py`, `calibrate.py`)**
   - Add private, stdlib-only module `vibe_cading/_user_config.py` (AGPLv3 header, **zero public classes** so `gen_engine_api.py` never catalogs it, zero CAD/MCP imports; added to `check_backend_isolation.py` `_SINGLE_FILES` and `LAYER_B_MODULES`):
     - `primary_checkout_root(repo_root: Path) -> Path`: if `(repo_root / ".git").is_file()`, parse the `gitdir: <path>` line (resolving relative to `repo_root`), read `<gitdir>/commondir` (resolving relative to `gitdir` **and calling `.resolve()`** — live `commondir` is relative `../..`, so without `.resolve()` `.name` is `".."` instead of `".git"`), and when `common_git_dir.name == ".git"`, return `common_git_dir.parent`. Otherwise return `repo_root`. Pure stdlib, zero subprocesses.
     - `xdg_user_config_dir() -> Path | None`: honors absolute `XDG_CONFIG_HOME` else `Path.home() / ".config"` (returns `None` on `RuntimeError`/`OSError`), appending `"vibe-cading"`.
     - `resolve_user_config_dir(repo_root: Path) -> Path | None`:
       1. If `VIBE_USER_CONFIG_DIR` is set in `os.environ` (non-empty; even if pointing to a non-existent temp directory): return `Path(val)` (airtight test/CI override).
       2. `primary = primary_checkout_root(repo_root)`: if `(primary / ".git").exists()` or `(primary / "pyproject.toml").exists()`, return `primary / "local"`.
       3. Fallback: `xdg_user_config_dir()` (for `pip install vibe-cading` consumers outside a git checkout).
   - Update `vibe_cading/print_settings.py::_resolve_user_file()` precedence:
     1. `VIBE_PRINT_PROFILES_USER_PATH` (explicit file override — kept #1 for backward compatibility and immutable ShareSnapshot replay; if set and the file exists, return it).
     2. If `VIBE_USER_CONFIG_DIR` is set in `os.environ` (non-empty): check **only** `Path(VIBE_USER_CONFIG_DIR) / "print_profiles_user.json"` and return `None` if absent — stops fallthrough so `tests/conftest.py` and `check_visual_contract_freshness.py` achieve airtight isolation (closing the residual `fdm_standard` shadow caveat documented in `vibe_cading/tools/check_visual_contract_freshness.py:93-103`).
     3. CWD overrides: `Path.cwd() / "local" / "print_profiles_user.json"`, then legacy `Path.cwd() / "print_profiles_user.json"`.
     4. Active checkout root: `_REPO_ROOT / "local" / "print_profiles_user.json"`, then legacy `_REPO_ROOT / "print_profiles_user.json"`.
     5. Primary checkout root (when `primary_root != _REPO_ROOT`, i.e., inside a linked `.worktrees/<slug>` worktree): `primary_root / "local" / "print_profiles_user.json"`, then legacy `primary_root / "print_profiles_user.json"`.
     6. XDG fallback: `${XDG_CONFIG_HOME:-~/.config}/vibe-cading/print_profiles_user.json`.
   - Update `vibe_cading/tools/calibrate.py::_resolve_calibrate_user_file()` precedence:
     1. Monkeypatched `_USER_FILE` (preserves unit test contract).
     2. Explicit `VIBE_PRINT_PROFILES_USER_PATH` (even before file creation).
     3. Explicit `VIBE_USER_CONFIG_DIR` → `Path(VIBE_USER_CONFIG_DIR) / "print_profiles_user.json"`.
     4. Existing file returned by `_resolve_user_file()` (updates in place — never creates a shadowing copy).
     5. Default creation path when no user file exists yet: if `resolve_user_config_dir(_REPO_ROOT)` returns a `Path`, use `<dir>/print_profiles_user.json` (i.e. `<primary_root>/local/print_profiles_user.json` inside a repo checkout or linked worktree, auto-creating `local/` on write; XDG fallback outside a repo checkout). If `resolve_user_config_dir(_REPO_ROOT)` returns `None` (non-repo install where `Path.home()` fails), fall back to `_DEFAULT_USER_FILE`.
   - Hygiene exclusions for `/local/`:
     - `.gitignore`: add `/local/` (secrets such as `.env` stay separate at repo root so they never enter a synced folder).
     - `.dockerignore`: add `/local/` (never bake personal config into images; `docker/compose.yaml` bind-mount still exposes it at runtime).
     - `.flake8`: add `local` to `exclude`.
     - `pytest.ini`: add `local` to `norecursedirs`.
   - Test and contract isolation (never `pop()` / `delenv()` env vars that `.env` can re-inject via `os.environ.setdefault` in `vibe_cading/_env.py:100`):
     - `tests/conftest.py::_isolate_user_profile_env`: set `monkeypatch.setenv("VIBE_USER_CONFIG_DIR", str(tmp_path / "_isolated_local"))`, `monkeypatch.setenv("VIBE_PRINT_PROFILES_USER_PATH", "")`, and `monkeypatch.setenv("VIBE_PRESETS_PATH", "")` (empty string blocks `os.environ.setdefault` while evaluating falsy in `if env_path:`). Keep `XDG_CONFIG_HOME` isolated as well.
     - `tests/test_tolerance_profile.py::test_resolve_user_file_cascade_including_xdg_config` and the 4 `commondir`-less synthetic worktree tests in `tests/tools/test_calibrate.py` (lines 841, 889, 925, 1149): unset `VIBE_USER_CONFIG_DIR` via `monkeypatch.delenv("VIBE_USER_CONFIG_DIR", raising=False)` (or add `commondir` fixtures where testing primary-checkout resolution) when testing the fallback chain, and add dedicated tests for `local/`, linked-worktree primary-checkout resolution, `VIBE_USER_CONFIG_DIR` airtight isolation, and a `.env` negative-control setting both `VIBE_PRINT_PROFILES_USER_PATH` and `VIBE_PRESETS_PATH`.
     - `vibe_cading/tools/check_visual_contract_freshness.py`: keep a module-level `_NO_USER_CFG_DIR = tempfile.TemporaryDirectory(prefix="vibe_no_user_cfg_")` alive for the process (no predictable shared `/tmp/` path), set `os.environ["VIBE_USER_CONFIG_DIR"] = _NO_USER_CFG_DIR.name`, and set `os.environ["VIBE_PRINT_PROFILES_USER_PATH"] = ""` (never `pop()`) alongside `os.environ["PRINT_PROFILE"] = "fdm_standard"` before importing `tools.preview` so neither `.env` nor `local/print_profiles_user.json` can ever shadow `fdm_standard` during freshness checks.
   - One-time local host migration (after Human Design Gate approval, outside git):
     - Move `/home/mchen/.config/vibe-cading/print_profiles_user.json` → `/workspaces/vibe-cading/local/print_profiles_user.json`.
     - Seed `/workspaces/vibe-cading/local/presets.toml` with the maintainer's personal presets currently in `build.toml` (the `bambu_p1s__petg` bushings, `MotorMountPlate` — flagging that its current uppercase `material = "PETG"` falls back to `fdm_standard` against lowercase `"petg"` in `vibe_cading/print_profiles.json:17`, pre-existing — `SlipperGearSteep`, SG90 servo suite, bearing sleeves, and `AxleToPinBoreAdapter`).
   - Sync compatibility: `local/` works identically as a cloned GitHub Gist (flat files only — `print_profiles_user.json` and `presets.toml`, unlisted rather than auth-gated private), a private companion git repo (recommended — auth-gated, supports subfolders), Syncthing/cloud folder, or symlink target. Parent `vibe-cading` ignores `/local/` completely, and the existing ban on `git clean -ff` protects nested `.git` directories.

2. **Component 2 — Layered Preset Registry (`build.toml` public example + `local/presets.toml` + `vibe_cading/tools/presets.py`)**
   - Repurpose root [`build.toml`](../../build.toml) as a small, curated **public OSS example preset registry** (zero personal `bambu_p1s__petg` keys, zero `experiments/`, zero `output/` paths). Proposed 6 library entries covering both CadQuery and `build123d`:
     1. `technic_beam_5stud` — `vibe_cading.lego.technic_beam.LegoTechnicBeam` (`length_in_studs = 5`)
     2. `technic_perp_liftarm_5hole` — `vibe_cading.lego.technic_beam_perp.PerpendicularHolesLiftarm` (`num_holes = 5`)
     3. `print_in_place_hinge` — `vibe_cading.mechanical.hinge.PrintInPlaceHinge` (`leaf_a_length = 20.0`, `leaf_b_length = 20.0`, `width = 20.0`, `thickness = 4.0`, `knuckle_diameter = 10.0`)
     4. `hex_hub_with_bearing` — `vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing.HexHubWithBearing`
     5. `arrma_223s_esc_mount` — `vibe_cading.rc.arrma_223s_esc_mount.Arrma223sEscMount` (`base_thickness = 7.0`, `accessory_thickness = 5.0`, `material = "petg"`)
     6. `cable_clip` — `vibe_cading.mechanical.enclosures.cable_clip.CableClip` (`backend = "build123d"`)
   - Personal user registry: `<user_config_dir>/presets.toml` (default `<primary_root>/local/presets.toml`, guarded against `resolve_user_config_dir(...) is None`; overridden by non-empty `VIBE_PRESETS_PATH` env var if set; isolated automatically when `VIBE_USER_CONFIG_DIR` points to an empty directory).
   - Missing-file semantics:
     - Absent default `REPO_ROOT / "build.toml"` (e.g., wheel-only install calling MCP `list_presets`): `load_presets(public_path=None)` returns `{}` (no crash).
     - Explicit `public_path` or explicit non-empty `VIBE_PRESETS_PATH` pointing to a non-existent file: raise `FileNotFoundError` loudly so typos never silently vanish.
     - Absent default `<user_config_dir>/presets.toml` (or `resolve_user_config_dir(...) is None`): return no local presets silently.
   - Shared TOML schema (identical in `build.toml` and `local/presets.toml`):
     ```toml
     [presets.<id>]
     model = "vibe_cading.lego.technic_beam.LegoTechnicBeam"
     description = "5-stud Lego Technic beam"
     tags = ["lego", "technic"]
     format = "step"        # optional, "step" | "stl" (default "step")
     backend = "cadquery"   # optional, "cadquery" | "build123d" (default "cadquery")
     notes = "..."          # optional print/orientation/fit notes

     [presets.<id>.params]
     length_in_studs = 5
     ```
   - New module `vibe_cading/tools/presets.py` (AGPLv3 header, pure stdlib `tomllib`/`os`/`pathlib`/`re`, **zero public classes**, zero CAD imports; added to `check_backend_isolation.py` `LAYER_B_MODULES`):
     - `load_presets(*, public_path=None, user_path=None, include_public=True, include_local=True) -> dict[str, dict[str, Any]]`: loads public `build.toml` (`source = "public"`), overlays user `presets.toml` (`source = "local"`, same ID replaces the public entry cleanly).
     - `list_presets(*, tag=None, query=None, source="all", backend="all", ...) -> list[dict[str, Any]]`: deterministic list sorted by `id` (filtering by exact tag membership, case-insensitive substring on `id`/`model`/`description`/`tags`/`notes`, `source`, and `backend`).
     - `get_preset(preset_id: str, ...) -> dict[str, Any]`: exact lookup; raises `KeyError` when missing.
     - Derived field `pinned_profile: str | None` computed from `params.get("profile") or params.get("material")` (when a non-empty string) so CLI/MCP callers and the profile-confirmation rule immediately see whether a preset ignores `PRINT_PROFILE`.
     - Strict validation (`ValueError` with preset ID context): ID matches `^[A-Za-z0-9][A-Za-z0-9_.-]*$`, `model` is a non-empty dotted path containing `.`, `format in {"step", "stl"}`, `backend in {"cadquery", "build123d"}`, `params` is a `dict`, `tags` is a `list[str]`.

3. **Component 3 — On-Demand Exporter CLI (`vibe_cading/tools/export.py`) & Retiring `build.py` / `output/`**
   - Delete root `build.py` and `vibe/commands/build.md`; add `vibe/commands/export.md`.
   - Update `vibe_cading/tools/check_backend_isolation.py`: remove `"build.py"` from `_SINGLE_FILES`, add `"vibe_cading/_user_config.py"` to `_SINGLE_FILES` and `LAYER_B_MODULES`, and add `"vibe_cading.tools.presets"` and `"vibe_cading.tools.export"` to `LAYER_B_MODULES`.
   - Keep `output/` in `.gitignore` so pre-existing local `output/` directories remain ignored and untracked; do not delete any user's local `output/` files autonomously.
   - New module `vibe_cading/tools/export.py` (AGPLv3 header, **zero public classes**, backend-neutral pure-OCP via `model_loader.load_solid` + `Solid.export_step` / `Solid.export_stl`):
     - `--list [--tag TAG] [--query TEXT] [--source all|public|local] [--backend all|cadquery|build123d] [--json]`
     - `--preset <id>` OR positional `<fqn.Class>` (mutually exclusive)
     - `--format step|stl` (precedence: explicit `--format` beats `--out` suffix `.stl`/`.step`/`.stp`, which beats preset `format`, which defaults to `"step"`)
     - `--out PATH` (defaults to `Path.cwd() / "tmp" / "exports" / f"{preset_id_or_ClassName}.{ext}"`, creating parent directories)
     - `--params k=v ...` (parsed via `model_loader.parse_params` and merged on top of natively typed preset `params`)
     - `--profile NAME` (sets `os.environ["PRINT_PROFILE"] = NAME` before model construction, prints the active resolved profile, and warns when the **merged effective** `params` carry a conflicting pinned `profile`/`material` kwarg — passing `--params profile=<NAME>` / `--params material=<NAME>` clears the warning)
     - `--stl-tolerance FLOAT` (default `0.03`, matching `Solid.export_stl` in `vibe_cading/geometry/solid.py:495`)
     - `--check-topology [--ignore N]` (runs `check_topology.check_solid` on the exported `Solid`, exiting non-zero on failure)

4. **Component 4 — Additive MCP Contract `1.1 -> 1.2` (`vibe_cading/mcp/`)**
   - Bump `TOOL_CONTRACT_VERSION = "1.2"` in [`vibe_cading/mcp/contract.py`](../../vibe_cading/mcp/contract.py) (additive minor bump — clarify at `contract.py:47` that relaxing `class_path` from required to optional when paired with an alternative `preset` arg is backward-compatible for all existing callers and does not trigger a `2.0` major bump). Also update `"seven"` tool-count docstrings in `vibe_cading/mcp/tools.py:16` and `vibe_cading/mcp/server.py:26,125`.
   - Add Tool 8 **`list_presets`** in [`vibe_cading/mcp/tools.py`](../../vibe_cading/mcp/tools.py):
     - `LIST_PRESETS_SCHEMA`: optional `tag` (`str`), `query` (`str`), `source` (`enum ["all", "public", "local"]`, default `"all"`), `backend` (`enum ["all", "cadquery", "build123d"]`, default `"all"`), `additionalProperties: False`.
     - Lazily imports `vibe_cading.tools.presets` (zero CAD kernel imports at module load or call time).
     - Returns `{"tool_contract_version": TOOL_CONTRACT_VERSION, "count": len(items), "presets": items}`.
   - Extend **`compile_model`** in `vibe_cading/mcp/tools.py`:
     - Add optional `preset: str` to `COMPILE_MODEL_SCHEMA`.
     - Remove `"class_path"` from JSON-Schema `required` (relaxing a required property is backward-compatible for all existing callers passing `class_path`).
     - Validate in handler that **exactly one** of `class_path` or `preset` is supplied (`_ToolError("bad_params", ...)` if neither or both).
     - When `preset` is supplied: resolve via `presets.get_preset(preset)` (raising `_ToolError("preset_not_found", ...)` on `KeyError`), merge caller `params` over natively typed TOML `entry["params"]`, default `outputs` to `[entry["format"]]` when `outputs` is omitted, and include `"preset": preset_id` in the returned payload.
     - **Typed-params bypass (no stringify corruption):** Add a `typed_params: bool = False` option in `_load_target` (bypassing `_params_object_to_kv` + `model_loader.parse_params` when `preset` is supplied) so natively typed TOML/JSON values — lists such as `PerpendicularHolesLiftarm.hole_axes = ["perp", "main", "perp"]`, nested dicts/tables, and numeric/bool-looking strings (`"001"`, `"true"`) — pass through to `cls(**params)` unmodified.
   - Regenerate `tests/mcp/tool_contract_snapshot.json` via `UPDATE_MCP_CONTRACT_SNAPSHOT=1 python3 -m pytest tests/mcp/test_tool_contract_snapshot.py`.
   - Update `tests/mcp/test_stdio_smoke.py` (8 tool names and `"1.2"`), add `tests/mcp/test_tools.py` tests for `list_presets` and `compile_model(preset=...)` (including a list-typed preset param such as `hole_axes` and zero-CadQuery `cable_clip` preset), and update `docs/mcp.md`.

5. **Component 5 — CI Topology Check Migration, Tool Cleanup & SemVer / Docs**
   - Add `tests/test_topology.py`:
     - Parameterized topology suite invoking `check_topology.check_solid` on:
       - All 15 unique classes / 19 parameterizations previously covered by `build.toml` (preserving the 3 documented multi-body allowlist overrides: `ServoMountAssembly = 1`, `SlipperGearSteep = 5`, `PrintInPlaceHinge = 1`), **and**
       - Every public preset in root `build.toml` (auto-loaded via `presets.load_presets(include_local=False)` so the public example manifest cannot bit-rot), plus schema validation of `build.toml`.
     - Backend-aware gating: CadQuery targets skipped when `VIBE_EXPECT_NO_CADQUERY == "1"` or `cadquery` is absent; `build123d` targets (`cable_clip`) run when `build123d` is installed (including `ci/test-build123d`).
   - Update [`vibe_cading/tools/check_topology.py`](../../vibe_cading/tools/check_topology.py): have `run_config_batch` (`--config`) delegate manifest parsing to `vibe_cading.tools.presets.load_presets(public_path=config_path, include_local=False)` rather than duplicating TOML parsing/validation, and drop the obsolete `--from-output` flag.
   - Update [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml):
     - Remove the `Build smoke + Topology check` (`python build.py --check-topology ...`) step from `build-and-contracts` (license headers are already enforced in `ci/lint`, and `tests/test_topology.py` runs in `ci/test` via `pytest tests/ -n auto`).
     - Add `tests/test_topology.py` to `ci/test-build123d`'s pytest invocation so `build123d` presets receive CI topology verification.
   - Bump [`pyproject.toml`](../../pyproject.toml) `[project].version` from `0.6.1` → `0.7.0` (retiring `build.py`, adding `export.py`, MCP `1.2`, `local/` config layout).
   - Refresh docs, tool docstrings, and instruction graph in the same PR (fresh-context review applies before merge):
     - Core docs & packaging: `README.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `docs/print-tolerances.md`, `docs/mcp.md`, `docs/agentic-workflow.md` (line 3), `docs/releasing.md` (line 121), `.github/workflows/release.yml` (line 101 — note `build.py` no longer shadows PyPA `build`; keep `pyproject-build`), `docker/compose.yaml` (lines 8, 55), `.env.example` (lines 13, 18, 35), `pytest.ini` (line 3 stale `>=3.10` comment vs `>=3.11`).
     - Tool/module docstrings & comments: `vibe_cading/print_settings.py` (lines 45-47, 677), `vibe_cading/tools/calibrate.py` (lines 23, 71, 95, 269, 486, 640, 855, 879, 891, 1230, 1431, 1499), `vibe_cading/tools/check_visual_contract_freshness.py` (lines 93-103), `vibe_cading/mcp/context.py` (line 125), `vibe_cading/mcp/tools.py` (line 16), `vibe_cading/mcp/server.py` (lines 26, 125).
     - Instruction graph & skills: `vibe/INSTRUCTIONS.md`, `vibe/INSTRUCTIONS-lineage.md`, `vibe/references/git-and-pr-policy.md`, `vibe/references/cad-pitfalls.md`, `vibe/references/step-and-validation.md`, `vibe/agents/reviewer.md`, `vibe/templates/_template_design.md` (lines 55-56, 94), `vibe/commands/init-workspace.md`, `vibe/commands/export.md` (replacing `build.md`), and `vibe/skills/material-selection/` (`SKILL.md:80`, `references/materials.md:161,170`, `references/verification.md:139,153,172`).

### Coordinate system
N/A — infrastructure, config-resolution, CLI, MCP, and CI refactor; zero CAD geometry or coordinate-frame changes.

### Visual contract (CAD tasks)
N/A — infrastructure/CLI/MCP/config refactor with zero geometry changes. No `_design_iso_ne.svg` is required or altered.

### Alternatives rejected
- **Keep `~/.config/vibe-cading/` as primary location:** Rejected by user — harder to sync with the project directory and invisible to `docker/compose.yaml` bind-mounts (which mount the repo root, not host `~/.config`).
- **Scatter loose gitignored files at repo root (`print_profiles_user.json`, `presets.toml`):** Rejected — requires per-file symlinks/sync rules instead of one clean gitignored `local/` sync target.
- **Delete `build.toml` completely:** Rejected by user — keeping a curated public example `build.toml` documents preset syntax and gives OSS users ready-to-export examples while keeping personal/R&D presets in `local/presets.toml`.
- **Keep batch `build.py` generating `output/`:** Rejected — stale local STEP files waste disk space, mix pinned/unpinned profiles, couple CI topology checks to a manual registration list, and force backend-filtering boilerplate onto `build.py`.
- **Shell out to `git rev-parse --git-common-dir` in `_user_config.py`:** Rejected — parsing the `.git` file + `commondir` in pure stdlib avoids subprocess overhead on every `import vibe_cading.print_settings` and works inside minimal containers without `git` on `PATH`.
- **Place `.env` inside `local/`:** Rejected — `.env` holds secrets (`GH_TOKEN`) and must stay separate at repo root so syncing `local/` (e.g. via Gist or companion repo) never risks leaking credentials.

## Dimension Table
N/A — no CAD geometry dimensions introduced or changed.

## Special Considerations
- **Backward compatibility for `print_profiles_user.json`:** Existing users with `print_profiles_user.json` at cwd, repo root, or `~/.config/vibe-cading/` keep working unchanged via fallback precedence, and `calibrate.py` updates any existing resolved file in place instead of creating a shadow copy.
- **Airtight test & visual-contract isolation:** `VIBE_USER_CONFIG_DIR` short-circuits fallthrough to cwd/repo/primary/XDG (only `VIBE_PRINT_PROFILES_USER_PATH` sits above it), preventing a maintainer's `local/print_profiles_user.json` from shadowing `fdm_standard` in `pytest` or `check_visual_contract_freshness.py`.
- **Zero-CadQuery & zero-MCP isolation:** `_user_config.py`, `presets.py`, `export.py`, and `mcp/tools.py` import zero CAD kernels and zero `mcp` SDK at module load time, verified by `check_backend_isolation.py` and `check_mcp_import_isolation.py`.
- **`engine_api.json` stability:** `_user_config.py`, `presets.py`, and `export.py` define zero public classes; `vibe_cading/engine_api.json` changed only to refresh `FreespinHexHub`'s docstring reference (and `pyproject.toml` bumps `0.6.1 -> 0.7.0` for the breaking `build.py` removal and additive MCP `1.2` / `export.py` surface).
- **Platform sync compatibility:** Keeping `VIBE_PRINT_PROFILES_USER_PATH` at #1 in `_resolve_user_file()` and `VIBE_USER_CONFIG_DIR` at #2 remains compatible with immutable snapshot replay (`--profile @/path/profile.json` / `--no-user-profiles`) discussed with sibling `vibe-cading-platform`.
- **Profile confirmation rule (PR #112):** `export.py` and `presets.py` surface `pinned_profile` directly so agents warn/confirm before exporting under either `PRINT_PROFILE` or a pinned preset `profile`/`material`.

## Data & Interface Contracts

### `vibe_cading/_user_config.py` (private, stdlib-only, zero public classes)
- `primary_checkout_root(repo_root: Path) -> Path`
- `xdg_user_config_dir() -> Path | None`
- `resolve_user_config_dir(repo_root: Path) -> Path | None`

### `vibe_cading/tools/presets.py` (stdlib-only, zero public classes)
- `DEFAULT_PUBLIC_MANIFEST: Path` (`REPO_ROOT / "build.toml"`)
- `resolve_user_presets_path() -> Path | None` (non-empty `VIBE_PRESETS_PATH` → returns `Path` even if absent so `load_presets` raises `FileNotFoundError`; else `cfg_dir = resolve_user_config_dir(REPO_ROOT)` → returns `None` if `cfg_dir is None` or `cfg_dir / "presets.toml"` does not exist)
- `load_presets(*, public_path: Path | None = None, user_path: Path | None = None, include_public: bool = True, include_local: bool = True) -> dict[str, dict[str, Any]]`
- `list_presets(*, tag: str | None = None, query: str | None = None, source: str = "all", backend: str = "all", ...) -> list[dict[str, Any]]`
- `get_preset(preset_id: str, ...) -> dict[str, Any]` (raises `KeyError` on unknown ID)
- Entry dict shape:
  - `id: str`
  - `model: str`
  - `description: str`
  - `tags: list[str]`
  - `format: Literal["step", "stl"]` (default `"step"`)
  - `backend: Literal["cadquery", "build123d"]` (default `"cadquery"`)
  - `notes: str`
  - `params: dict[str, Any]`
  - `source: Literal["public", "local"]`
  - `pinned_profile: str | None`

### `vibe_cading/tools/export.py` (stdlib-only at import, zero public classes)
- Flags: `--list`, `--tag`, `--query`, `--source {all,public,local}`, `--backend {all,cadquery,build123d}`, `--json`, `--preset ID`, positional `TARGET` (mutually exclusive with `--preset`), `--format {step,stl}`, `--out PATH`, `--params k=v ...`, `--profile NAME`, `--stl-tolerance FLOAT` (default `0.03`), `--check-topology`, `--ignore INT` (default `0`).
- Exit codes: `0` on success, non-zero on unknown preset/bad args/build failure/topology failure.

### MCP `TOOL_CONTRACT_VERSION = "1.2"`
- **New tool `list_presets`**: args `{tag?: str, query?: str, source?: "all"|"public"|"local", backend?: "all"|"cadquery"|"build123d"}` → `{tool_contract_version, count, presets}`.
- **Updated tool `compile_model`**: `class_path` optional in schema (no longer in `required`), `preset?: str` added; handler requires **exactly one** of `class_path` or `preset` (`bad_params` otherwise), returns `preset_not_found` on unknown preset, merges caller `params` over natively typed TOML `preset["params"]` (via `typed_params=True` bypass in `_load_target` — no stringify/reparse corruption), defaults `outputs` to `[preset["format"]]` when omitted, and echoes `"preset": preset_id` when compiled from a preset.

## Implementation Plan
- [x] **T1** — Add `vibe_cading/_user_config.py`, update `vibe_cading/print_settings.py::_resolve_user_file()`, `vibe_cading/tools/calibrate.py::_resolve_calibrate_user_file()`, `vibe_cading/tools/check_visual_contract_freshness.py`, `tests/conftest.py`, and add `/local/` exclusions to `.gitignore`, `.dockerignore`, `.flake8`, and `pytest.ini`.
- [x] **T2** — Add `vibe_cading/tools/presets.py` and repurpose root `build.toml` as the 6-entry curated public example preset registry (zero personal keys, zero `experiments/`, zero `output` paths).
- [x] **T3** — Add `vibe_cading/tools/export.py` and `vibe/commands/export.md`; remove `build.py` and `vibe/commands/build.md`; update `vibe_cading/tools/check_backend_isolation.py` (`_SINGLE_FILES` and `LAYER_B_MODULES`).
- [x] **T4** — Bump `vibe_cading/mcp/contract.py` to `"1.2"`, implement `list_presets` and `compile_model(preset=...)` in `vibe_cading/mcp/tools.py`, regenerate `tests/mcp/tool_contract_snapshot.json`, and update `tests/mcp/test_stdio_smoke.py` and `tests/mcp/test_tools.py`.
- [x] **T5** — Add `tests/test_topology.py` (all 15 classes / 19 legacy parameterizations with the 3 multi-body overrides + all public `build.toml` presets + schema validation, backend-aware skipping for zero-CadQuery `ci/test-build123d`); update `vibe_cading/tools/check_topology.py` (`[presets.<id>]` manifest format, drop `--from-output`); update `.github/workflows/ci.yml`.
- [x] **T6** — Add unit tests in `tests/test_tolerance_profile.py`, `tests/tools/test_calibrate.py`, `tests/tools/test_presets.py`, and `tests/tools/test_export.py`; verify `flake8`, `check_backend_isolation.py`, `check_mcp_import_isolation.py`, `check_license_headers.py`, `check_doc_links.py`, `gen_engine_api.py --check`, full `pytest`, and zero-CadQuery `build123d` checks.
- [x] **T7** — Bump `pyproject.toml` `0.6.1 -> 0.7.0`, update `CHANGELOG.md`, `README.md`, `CONTRIBUTING.md`, `docs/print-tolerances.md`, `docs/mcp.md`, `docs/agentic-workflow.md`, `docs/releasing.md`, `.github/workflows/release.yml`, `docker/compose.yaml`, `.env.example`, `pytest.ini`, tool/module docstrings (`print_settings.py`, `calibrate.py`, `check_visual_contract_freshness.py`, `mcp/{context,tools,server}.py`), and instruction graph (`vibe/INSTRUCTIONS.md`, `vibe/INSTRUCTIONS-lineage.md`, `vibe/references/git-and-pr-policy.md`, `vibe/references/cad-pitfalls.md`, `vibe/references/step-and-validation.md`, `vibe/agents/reviewer.md`, `vibe/templates/_template_design.md`, `vibe/commands/init-workspace.md`, `vibe/skills/material-selection/{SKILL.md,references/materials.md,references/verification.md}`).
- [ ] **T8** — (After merge, outside git) Migrate `/home/mchen/.config/vibe-cading/print_profiles_user.json` → `/workspaces/vibe-cading/local/print_profiles_user.json` and seed `/workspaces/vibe-cading/local/presets.toml` with the maintainer's personal presets from pre-migration `build.toml`.

## Tests

| # | Test description | Expected assertion & falsifier | File / location |
|---|---|---|---|
| 1 | `primary_checkout_root()` & `resolve_user_config_dir()` across primary checkout, linked worktree (`.git` file + `commondir`), pip-install dir (no `.git`/`pyproject.toml`), and `VIBE_USER_CONFIG_DIR` | Worktree resolves to `<primary>/local`, non-repo falls back to XDG, `VIBE_USER_CONFIG_DIR` overrides even when nonexistent. Falsifier: worktree returning `<worktree>/local` or ignoring `VIBE_USER_CONFIG_DIR`. | `tests/test_tolerance_profile.py` |
| 2 | `_resolve_user_file()` full precedence & airtight `.env` isolation | `VIBE_PRINT_PROFILES_USER_PATH` > `VIBE_USER_CONFIG_DIR` (short-circuits to `None` if absent) > cwd `local/` > cwd legacy > repo `local/` > repo legacy > primary `local/` > primary legacy > XDG; negative-control `.env` setting both `VIBE_PRINT_PROFILES_USER_PATH` and `VIBE_PRESETS_PATH` cannot leak through `=""` isolation. Falsifier: ambient `local/`, XDG, or `.env` leaking through `VIBE_USER_CONFIG_DIR` / `=""` isolation. | `tests/test_tolerance_profile.py` |
| 3 | `calibrate.py` write target selection | Updates existing file in place; creates `<primary>/local/print_profiles_user.json` when none exists inside a checkout/worktree; respects `VIBE_USER_CONFIG_DIR` and `VIBE_PRINT_PROFILES_USER_PATH`. Falsifier: creating a shadowing worktree-local file or bypassing `VIBE_USER_CONFIG_DIR`. | `tests/tools/test_calibrate.py` |
| 4 | `presets.py` schema validation, overlay merge, filtering, and `pinned_profile` | Rejects bad IDs/models/formats/backends/non-dict `params`; `local` overrides `public` on same ID; filters by `tag`/`query`/`source`/`backend`; surfaces `pinned_profile` for `profile`/`material`. Falsifier: silent acceptance of invalid format or `public` overwriting `local`. | `tests/tools/test_presets.py` |
| 5 | `export.py` CLI `--list`, `--preset` (with override `--params` & `--profile`), positional class export, STEP/STL suffix inference, and `--check-topology` | Writes valid non-empty STEP/STL to `--out` (or default `tmp/exports/`), emits warning on pinned profile override, exits non-zero on missing preset / mutually exclusive arg error / topology fail. Falsifier: ignoring override params or exiting 0 on bad preset. | `tests/tools/test_export.py` |
| 6 | MCP `1.2` `list_presets`, `compile_model(preset=...)`, typed-params round-trip, snapshot, and stdio round-trip (incl. zero-CQ `cable_clip` preset) | Tool count == 8, `tool_contract_version == "1.2"`, `compile_model` rejects both-or-neither `class_path`/`preset` (`bad_params`) and unknown preset (`preset_not_found`), merges `params` without stringify corruption (assert list-typed preset param e.g. `hole_axes = ["perp", "main", "perp"]` arrives as a Python `list`), defaults `outputs` to `[preset.format]`. Falsifier: snapshot drift, missing `preset` echo, or `hole_axes` corrupted into a `str`. | `tests/mcp/test_tools.py`, `tests/mcp/test_tool_contract_snapshot.py`, `tests/mcp/test_stdio_smoke.py` |
| 7 | Representative-scale multi-backend topology & CI pipeline | All 15 classes / 19 legacy parameterizations (with exact 3 allowlist overrides) + all 6 public `build.toml` presets pass `check_solid`; `build.toml` parses cleanly with zero schema errors; `ci/lint`, `ci/test`, `ci/build-and-contracts`, `ci/test-build123d` (including `tests/test_topology.py`), and `engine-api` all green. Falsifier: any disconnected body exceeding `ignore + 1`, broken `build.toml` entry, or CI regression after removing `build.py`. | `tests/test_topology.py`, `.github/workflows/ci.yml` |

## Success Criteria
1. All non-secret user files resolve cleanly from `<primary_root>/local/` across the primary checkout, linked `.worktrees/<slug>` worktrees, and Docker bind-mounts, with airtight `VIBE_USER_CONFIG_DIR` isolation in `pytest` and `check_visual_contract_freshness.py`.
2. Root `build.toml` is a clean 6-entry public example preset registry (zero personal keys, zero `experiments/`, zero `output/` paths); `build.py` and `vibe/commands/build.md` are removed.
3. `vibe_cading/tools/export.py` exports STEP and STL on demand from presets or arbitrary class paths with zero CadQuery coupling for `build123d` targets.
4. MCP `TOOL_CONTRACT_VERSION == "1.2"` exposes `list_presets` and `compile_model(preset=...)` with passing contract snapshot and stdio smoke tests.
5. `tests/test_topology.py` guards all 19 legacy parameterizations plus all 6 public `build.toml` presets in CI across CadQuery and `build123d`.
6. Existing `/home/mchen/.config/vibe-cading/print_profiles_user.json` is migrated to `/workspaces/vibe-cading/local/print_profiles_user.json` and maintainer presets are seeded in `/workspaces/vibe-cading/local/presets.toml` after approval.

## Out of Scope
- Sibling `vibe-cading-platform` protocol sync (`DesignSpec`, `ParamSpec`, `design_build.py`, `AssetRef`, `manifest.json`, hybrid thumbnails) — tracked separately.
- Apache-2.0 relicensing & contributor-consent audit (explicitly mentioned in peer inbox note; separate policy-level decision requiring its own human authorization).
- Moving `.env` into `local/` (`.env` holds `GH_TOKEN` and remains separate at repo root).
- Deleting pre-existing files inside the user's local gitignored `output/` directory (left untouched unless the user explicitly asks).
- Creating a GitHub Gist or private companion repo automatically (user's choice after reviewing the Gist caveats).

## Known Risks & Mitigations

| Risk | Mitigation |
|---|---|
| `local/print_profiles_user.json` shadows `fdm_standard` during `pytest` or visual-contract checks | Set `VIBE_USER_CONFIG_DIR` to an isolated/non-existent path in `tests/conftest.py` and `check_visual_contract_freshness.py`; short-circuit fallback when set. |
| Git worktree `.git` file points to non-standard layout (e.g. symlinked paths or submodules without `commondir`) | Check `(repo_root / ".git").is_file()`, handle missing `commondir` gracefully, verify `common_git_dir.name == ".git"`, else return `repo_root`. |
| Accidentally dropping topology regression coverage when deleting `build.py` | Migrate all 15 classes / 19 parameterizations (with the exact 3 multi-body overrides) **plus** all public `build.toml` entries into `tests/test_topology.py` in the same PR. |
| `VIBE_PRINT_PROFILES_USER_PATH` left set in ambient shell or `.env` breaks `check_visual_contract_freshness.py` / `pytest` | Assign `os.environ["VIBE_PRINT_PROFILES_USER_PATH"] = ""` (never `pop()`/`delenv()`, which `.env` `os.environ.setdefault` overrides) alongside a process-scoped `TemporaryDirectory` for `VIBE_USER_CONFIG_DIR` before importing `tools.preview`. |
| Existing callers or docs still invoking `python build.py` | Bump `pyproject.toml` minor version (`0.6.1 -> 0.7.0`), document migration to `export.py` in `CHANGELOG.md`, `README.md`, `CONTRIBUTING.md`, and replace `vibe/commands/build.md` with `export.md`. |
| `local/` accidentally swept into Docker build context, `flake8`, or `pytest` | Add `/local/` / `local` to `.gitignore`, `.dockerignore`, `.flake8`, and `pytest.ini` in T1. |
| User stores `.env` secrets inside a synced GitHub Gist | Explicitly keep `.env` at repo root and document that Gists are unlisted rather than auth-gated private. |

---

## Decisions & Notes
- **User choices locked (2026-12-18):**
  - Directory name: `local/` (gitignored under primary checkout root).
  - Scope: Option (b) — move user config to `local/` **and** replace batch `build.toml`/`build.py`/`output/` with layered preset registry (`build.toml` public example + `local/presets.toml`) + on-demand `export.py` + MCP `1.2`.
- **Note on `f4b7fd5` (PR #116):** Four tool-agnostic engineering skills landed on `main` right before this worktree was branched; `vibe/skills/material-selection/` cites `print_profiles_user.json` resolution and should be checked during T7 doc refresh.

---

## Sign-Off

### Pre-Implementation Gates
- [x] **Pre-code Independent Reviewer** *(required for large architectural / shared-contract / multi-PR briefs)* — verdict appended below (`APPROVE WITH COMMENTS`, Pass 2 after Pass 1 `BLOCK` fixes)
- [x] **Human Design Gate** *(explicit approval required before coding T1–T8 and migrating `~/.config/vibe-cading/print_profiles_user.json`)* — approved 2026-12-18 (`"Approve all"`)

### Implementation & Verification
- [ ] All Implementation Plan tasks completed (`[x]`)
- [ ] Validation & tests passed — summary: <!-- pending -->
- [ ] Live viewer / visual proof *(N/A — no geometry changes)*

### Post-Implementation / PR Review
- [ ] **Independent Reviewer** (fresh-context PR diff review via `vibe/agents/reviewer.md`) — verdict: <!-- pending -->
- [ ] **Merged** — <!-- pending -->

---

## Independent Review Log
<!-- Appended by pre-code fresh-context reviewer subagent(s) with verdict, findings, and verified checks. -->

### Pass 1 — Pre-Code Independent Review (2026-12-18)

- **Verdict:** `BLOCK`

#### Blocking Findings

1. **`pop()` / `delenv()` breaks the stated airtight-isolation invariant against `.env` (`os.environ.setdefault`)**
   - **Where:** Design brief lines 50, 52, 230 (Component 1 / Known Risks).
   - **What is wrong:** Brief lines 52 and 230 instruct `check_visual_contract_freshness.py` to *"pop/isolate `VIBE_PRINT_PROFILES_USER_PATH`"* before importing `tools.preview`, and brief line 50 instructs `tests/conftest.py` to *"clear `VIBE_PRESETS_PATH`"* alongside its existing `monkeypatch.delenv("VIBE_PRINT_PROFILES_USER_PATH", raising=False)` (`tests/conftest.py:27`).
   - **Empirical evidence:** `vibe_cading/_env.py:100` applies `.env` entries with `os.environ.setdefault(k.strip(), v)`, and `vibe_cading/print_settings.py:138` calls `load_env_file()` at module import time (triggered transitively by `vibe_cading/tools/check_visual_contract_freshness.py:112`, `from vibe_cading.tools.preview import export_previews`). Popping or deleting a variable lets any matching entry in cwd/repo-root `.env` re-enter `os.environ`. Because `VIBE_PRINT_PROFILES_USER_PATH` sits at precedence #1 above `VIBE_USER_CONFIG_DIR`, a `.env` entry completely defeats airtight isolation in both `check_visual_contract_freshness.py` and `pytest` (and `VIBE_PRESETS_PATH` similarly leaks once any test in the session triggers `load_env_file()`).
   - **Fix required:** Update brief lines 50, 52, and 230 (and Test #2) to set `os.environ["VIBE_PRINT_PROFILES_USER_PATH"] = ""` (never `pop()`) in `check_visual_contract_freshness.py`, and use `monkeypatch.setenv("VIBE_PRINT_PROFILES_USER_PATH", "")` + `monkeypatch.setenv("VIBE_PRESETS_PATH", "")` in `tests/conftest.py` (`if env_path:` treats `""` as falsy while blocking `os.environ.setdefault`). Add a negative-control test with a `.env` setting both variables.

2. **MCP `compile_model(preset=...)` will corrupt typed TOML `params` via `_params_object_to_kv` + `model_loader.parse_params`**
   - **Where:** Design brief lines 111, 184 (Component 4 / Data & Interface Contracts / T4).
   - **What is wrong:** Brief line 111 specifies merging caller `params` over `entry["params"]` in `compile_model(preset=...)`, without addressing `_load_target`'s unconditional stringify-and-reparse pipeline.
   - **Empirical evidence:** `vibe_cading/mcp/tools.py:353-363` (`_params_object_to_kv`) converts every value via `f"{k}={v}"`, and `vibe_cading/mcp/tools.py:400-403` unconditionally passes that list to `model_loader.parse_params(...)` (`vibe_cading/tools/model_loader.py:167-196`), which casts `int -> float -> bool -> str`. Any TOML list param (e.g., `PerpendicularHolesLiftarm.hole_axes = ["perp", "main", "perp"]` — one of the 6 public preset classes, `vibe_cading/lego/technic_beam_perp.py:194`), nested dict/table, or numeric/bool-looking string (`"001"`, `"true"`) will be silently corrupted into a wrong-typed value (e.g., `"['perp', 'main', 'perp']"`). By contrast, `export.py` (brief line 96) avoids this by running `parse_params` only on CLI `k=v` strings and merging over typed TOML `preset["params"]`.
   - **Fix required:** Specify in Component 4 / T4 that `compile_model(preset=...)` bypasses `_params_object_to_kv` + `parse_params` for natively typed TOML/JSON params (e.g., a typed-params path in `_load_target`) so list, dict, and string params round-trip intact, and add a Test #6 assertion covering a list-typed preset param (such as `hole_axes`).

#### Non-Blocking Notes

1. **Wrong test name cited & `commondir`-less worktree fixtures (brief line 51):** `tests/test_tolerance_profile.py::test_xdg_config_fallback_and_precedence` does not exist; the live function is `tests/test_tolerance_profile.py:1093::test_resolve_user_file_cascade_including_xdg_config`. Also, all 4 XDG worktree tests in `tests/tools/test_calibrate.py` (lines 841, 889, 925, 1149) write a synthetic `.git` file (`gitdir: /tmp/fake/.git/worktrees/wt\n`) with no `commondir` and do not clear `VIBE_USER_CONFIG_DIR` — under `_user_config.py`, `primary_checkout_root(wt_dir)` falls back to `wt_dir`, and `(wt_dir / ".git").exists()` makes `resolve_user_config_dir(wt_dir)` return `wt_dir / "local"` instead of XDG. *Predicted cost if deferred:* brief/test-update mismatch and surprise failures during T1.
2. **Explicitly require `.resolve()` on `commondir` in `primary_checkout_root` (brief line 25):** Live `.git/worktrees/local-config-and-presets/commondir` contains the relative path `../..`. Without `.resolve()`, `(gitdir / "../..").name` evaluates to `".."`, not `".git"`. *Predicted cost if deferred:* linked worktrees silently fail to match `common_git_dir.name == ".git"` and resolve to `<worktree>/local/`.
3. **Null-guards and missing-file semantics for `presets.py` / `calibrate.py` (brief lines 43, 81, 162):** Guard `resolve_user_config_dir(...) is None` before joining `/ "presets.toml"` or `/ "print_profiles_user.json"` (non-repo install where `Path.home()` fails). Specify whether explicit `VIBE_PRESETS_PATH` pointing to a non-existent file fails loudly (`FileNotFoundError`) or is skipped, and whether `load_presets(public_path=None)` returns `{}` when `REPO_ROOT / "build.toml"` is absent (e.g., wheel-only install calling MCP `list_presets`). *Predicted cost if deferred:* `TypeError` on `None / ...`, silent env-var typos, or crashes outside a git checkout.
4. **Fixed shared temp path in `check_visual_contract_freshness.py` (brief line 52):** `Path(tempfile.gettempdir()) / "vibe_cading_no_user_config"` is predictable in shared `/tmp`. Keeping a module-level `tempfile.TemporaryDirectory(prefix="vibe_no_user_cfg_")` alive for the process avoids accidental cross-run/multi-user interference. *Predicted cost if deferred:* low; a stray file/dir at that path could shadow `fdm_standard`.
5. **Minor `export.py` contract ambiguities (brief lines 94–98):** `--stl-tolerance` default `0.05` diverges from `Solid.export_stl` (`0.03`, `vibe_cading/geometry/solid.py:495`) and `gen_gallery.py` (`0.04`, `vibe_cading/tools/gen_gallery.py:134`). Also clarify that (a) the `--profile` pinned warning inspects the **merged** effective `params` (so `--params profile=<X>` / `--params material=<X>` clears a conflicting-pin warning), (b) explicit `--format` overrides `--out` suffix, and (c) default `tmp/exports/` resolves relative to `cwd` vs `REPO_ROOT`. Also note for T8 seeding: `MotorMountPlate` pins uppercase `material = "PETG"` (`build.toml:62`), while `vibe_cading/print_profiles.json:17` defines lowercase `"petg"`, so it currently falls back to `fdm_standard` with a warning (pre-existing). *Predicted cost if deferred:* minor UX/mesh-density inconsistencies vs MCP `compile_model` (`0.03`).
6. **`check_topology.py` reuse (brief line 121):** Have `run_config_batch` delegate parsing to `vibe_cading.tools.presets.load_presets(public_path=config_path, include_local=False)` rather than duplicating TOML parsing/validation. *Predicted cost if deferred:* parallel manifest parser that can drift from `presets.py`.
7. **MCP `1.2` policy wording & "seven tools" docstrings (brief lines 102–113):** `vibe_cading/mcp/contract.py:47` lists *"change an arg's type or required-ness"* as breaking (`2.0`); relaxing `class_path` from required to optional (paired with `preset`) is backward-compatible for existing callers, so clarify that rationale in `contract.py` when bumping to `"1.2"`. Update `"seven"` tool references in `vibe_cading/mcp/tools.py:16` and `vibe_cading/mcp/server.py:26,125` alongside `tests/mcp/test_stdio_smoke.py:89` and `docs/mcp.md`. *Predicted cost if deferred:* policy/docstring drift confusing future audits.
8. **Additional live references missed in T7 (brief lines 126, 193):**
   - `docs/agentic-workflow.md:3` (explicit `build.toml` registration)
   - `vibe/templates/_template_design.md:55-56,94` (`python3 build.py`, `build.py 19/19`)
   - `docker/compose.yaml:8,55` (`python3 build.py`, `build.py`)
   - `.env.example:13,18,35` (`print_profiles_user.json`)
   - `vibe_cading/mcp/context.py:125` (`print_profiles_user.json`)
   - `vibe_cading/print_settings.py:45-47,677` and `vibe_cading/tools/calibrate.py:23,71,95,269,486,640,855,879,891,1230,1431,1499` (docstrings / user-facing messages)
   - `vibe_cading/tools/check_visual_contract_freshness.py:93-103` (residual caveat comment)
   - `.github/workflows/release.yml:101` & `docs/releasing.md:121` (note `build.py` no longer shadows PyPA `build`; keep `pyproject-build`, refresh prose)
   - `pytest.ini:3` (stale `>=3.10` comment vs `pyproject.toml:13` `requires-python = ">=3.11"`, which `tomllib` depends on)
   - Exact `vibe/skills/material-selection/` hits: `SKILL.md:80`, `references/materials.md:161,170`, `references/verification.md:139,153,172`.
   - *Predicted cost if deferred:* stale `build.py` / XDG instructions surviving in contributor docs, templates, and tool messages.

#### Verified Checks
- Confirmed worktree root: `git rev-parse --show-toplevel` → `/workspaces/vibe-cading/.worktrees/local-config-and-presets` (`HEAD` at `f4b7fd5`, only untracked file is this design brief).
- Checked brief relative links: `python3 vibe_cading/tools/check_doc_links.py docs/design_plans/2026-12-18-local-config-and-presets_design.md` → `OK: no broken relative links in 1 scanned Markdown file(s).`
- Verified `build.toml` inventory: exactly 19 `[[build]]` entries / 15 unique classes; all 6 proposed public presets verified against live constructors (`LegoTechnicBeam`, `PerpendicularHolesLiftarm`, `PrintInPlaceHinge`, `HexHubWithBearing`, `Arrma223sEscMount` with `DEFAULT_BASE_THICKNESS=7.0`, `DEFAULT_ACCESSORY_THICKNESS=5.0`, `material="petg"`, and `CableClip`).
- Verified isolation/packaging/CI invariants against live files: `vibe_cading/print_settings.py`, `vibe_cading/_env.py`, `vibe_cading/tools/calibrate.py`, `vibe_cading/tools/check_visual_contract_freshness.py`, `tests/conftest.py`, `vibe_cading/tools/check_backend_isolation.py`, `vibe_cading/tools/check_mcp_import_isolation.py`, `vibe_cading/tools/check_license_headers.py`, `vibe_cading/tools/gen_engine_api.py`, `vibe_cading/tools/engine_api/extractor.py`, `vibe_cading/tools/check_topology.py`, `vibe_cading/tools/model_loader.py`, `vibe_cading/geometry/solid.py`, `vibe_cading/mcp/contract.py`, `vibe_cading/mcp/tools.py`, `tests/mcp/test_tool_contract_snapshot.py`, `tests/mcp/test_stdio_smoke.py`, `tests/mcp/test_errors.py`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `requirements-ci.txt`, `requirements-ci-build123d.txt`, `pyproject.toml` (`version = "0.6.1"`, `requires-python = ">=3.11"`), `.gitignore`, `.dockerignore`, `.flake8`, `pytest.ini`, `docker/compose.yaml`, `hatch_build.py`.
- Verified live worktree git metadata: `.git` contains `gitdir: /workspaces/vibe-cading/.git/worktrees/local-config-and-presets` and its `commondir` contains `../..`.
- Verified host migration paths exist/absent as stated: `/home/mchen/.config/vibe-cading/print_profiles_user.json` exists (479 bytes); `/workspaces/vibe-cading/local` does not exist.
- Verified repo-wide `git grep` for `build.py`, `build.toml`, `--from-output`, `print_profiles_user.json`, `XDG_CONFIG_HOME`, `VIBE_PRINT_PROFILES_USER_PATH`, `xdg`, `check_topology`, `export_stl`, and MCP tool count / `required` assertions.

### Pass 2 — Pre-Code Independent Review (2026-12-18)

- **Verdict:** `APPROVE WITH COMMENTS`

#### Blocking Findings
None. Both Pass 1 blocking findings are resolved:
- **Pass 1 #1 (`.env` `os.environ.setdefault` vs `pop()`/`delenv()`):** Resolved in lines 50, 52, 209, and 238 — `tests/conftest.py` and `check_visual_contract_freshness.py` assign `""` (falsy in `if env_path:` while blocking `os.environ.setdefault` at `vibe_cading/_env.py:100`) and pin `VIBE_USER_CONFIG_DIR` to an isolated temp directory (module-level `tempfile.TemporaryDirectory` in `check_visual_contract_freshness.py`), with a `.env` negative-control test specified in Test #2.
- **Pass 1 #2 (MCP `compile_model(preset=...)` typed-params corruption):** Resolved in lines 116, 192, and 213 — `typed_params: bool = False` bypasses `_params_object_to_kv` + `model_loader.parse_params` (`vibe_cading/mcp/tools.py:353-363,400-403`) for preset calls, and Test #6 asserts `hole_axes = ["perp", "main", "perp"]` arrives as a Python `list`.

#### Non-Blocking Notes
1. **Explicit `user_path` missing-file semantics & `.env` visibility in `presets.py` (brief lines 69, 84, 170):** Clarify that an explicit `user_path` pointing to a missing file raises `FileNotFoundError` symmetrically with explicit `public_path` and non-empty `VIBE_PRESETS_PATH`. Also note pure-stdlib `presets.py` does not call `load_env_file()`, so `VIBE_PRESETS_PATH` / `VIBE_USER_CONFIG_DIR` set only in `.env` will not be seen by `export.py --list` or MCP `list_presets` unless `print_settings` / `lego.constants` was imported first (process env works). *Predicted cost if deferred:* minor surprise if a user puts `VIBE_PRESETS_PATH` in `.env` or passes a typo'd `user_path`.
2. **Backend `importorskip` gating for new `tests/mcp/test_tools.py` preset tests (brief line 118):** `requirements-ci.txt` installs `cadquery==2.8.0` without `build123d`, while `requirements-ci-build123d.txt` installs `build123d==0.12.0` without `cadquery`. Gate the `PerpendicularHolesLiftarm` (`hole_axes`) preset test with `pytest.importorskip("cadquery")` and the `cable_clip` preset test with `pytest.importorskip("build123d")`, matching `tests/mcp/test_tools.py:22,147`. *Predicted cost if deferred:* `ModuleNotFoundError` in one of the two CI jobs during T4.
3. **`compile_model(preset=...)` input validation & `check_topology.py` cleanup detail (brief lines 114–115, 126, 192):** Validate `preset is not None` for non-empty `str` so `{"class_path": "a.B", "preset": ""}` or `{"preset": 123}` raises `bad_params` cleanly rather than treating empty `preset` as absent or crashing in `get_preset`. In `check_topology.py:128,169`, remove `from_output` from `run_config_batch`'s signature and update the `--ignore-override` warning text from `[[build]]` to `[presets.<id>]`. *Predicted cost if deferred:* minor error-path/message polish during T4/T5.
4. **Deduplicating topology rows & narrowing `test_calibrate.py` updates (brief lines 51, 123–124):** Five of the six public `build.toml` entries overlap the 19 legacy parameterizations (only `cable_clip` is net-new), so deduplicating `(model, sorted_params)` in `tests/test_topology.py` avoids running 5 duplicate CadQuery builds per `ci/test` run. In `tests/tools/test_calibrate.py`, lines 841 and 1149 still resolve and update the existing XDG file via step 4 once `VIBE_USER_CONFIG_DIR` is unset, and line 925 passes via explicit `VIBE_PRINT_PROFILES_USER_PATH`; only line 889 (`test_calibrate_first_write_in_worktree_targets_xdg_config`) changes write target to `local/` and needs expectation/fixture updates. *Predicted cost if deferred:* 5 redundant CadQuery builds per CI run and minor unnecessary test churn in T1.
5. **Minor residual `build.py` / `build.toml` docstring mentions outside T7's list:** `tests/lego_adapters/test_axle_hex_hub_adapter.py:26`, `vibe_cading/tools/calibrate.py:352,615`, `vibe_cading/rc/freespin_hex_hub.py:27,74`, `vibe_cading/lego/technic_l_liftarm.py:19`, `vibe_cading/lego/axle_cross_hole_gauge.py:141`, `vibe_cading/lego/axle_hole_gauge.py:91`, `vibe_cading/mechanical/calibration/m3_clearance_gauge.py:93`, and `vibe_cading/mechanical/calibration/m3_nut_pocket_gauge.py:104` carry minor mentions worth checking opportunistically in T7. *Predicted cost if deferred:* harmless stale docstrings.

#### Verified Checks
- Confirmed worktree root & state: `git -C /workspaces/vibe-cading/.worktrees/local-config-and-presets rev-parse --show-toplevel` → `/workspaces/vibe-cading/.worktrees/local-config-and-presets`, `HEAD` at `f4b7fd5`, only untracked file is this design brief.
- Grepped `## Independent Review Log` → single match at line 270; appended Pass 2 without duplicating headings.
- Checked brief relative links: `python3 vibe_cading/tools/check_doc_links.py .../docs/design_plans/2026-12-18-local-config-and-presets_design.md` → `OK: no broken relative links in 1 scanned Markdown file(s).`
- Verified live worktree git metadata via Python probe: `.git` contains `gitdir: /workspaces/vibe-cading/.git/worktrees/local-config-and-presets\n`; `commondir` contains `../..`; unresolved `.name == '..'`; resolved `/workspaces/vibe-cading/.git` has `.name == '.git'` and `.parent == /workspaces/vibe-cading`.
- Verified `build.toml` inventory via `tomllib`: 19 `[[build]]` entries, 15 unique classes; confirmed `build.toml:62` pins uppercase `material = "PETG"` vs lowercase `"petg"` in `vibe_cading/print_profiles.json:17`; confirmed all 6 proposed public preset constructors (`LegoTechnicBeam`, `PerpendicularHolesLiftarm`, `PrintInPlaceHinge`, `HexHubWithBearing`, `Arrma223sEscMount` with `DEFAULT_BASE_THICKNESS=7.0`, `DEFAULT_ACCESSORY_THICKNESS=5.0`, `material="petg"`, and `CableClip`).
- Verified live files and line citations: `vibe_cading/_env.py:100`, `vibe_cading/print_settings.py:45-47,138,505-541,645-683,677`, `vibe_cading/tools/calibrate.py:23,71,82,87-115,269,352,486,615,640,855,879,891,1230,1431,1499`, `vibe_cading/tools/check_visual_contract_freshness.py:93-112`, `vibe_cading/tools/check_backend_isolation.py:47-100`, `vibe_cading/tools/check_mcp_import_isolation.py`, `vibe_cading/tools/check_license_headers.py`, `vibe_cading/tools/check_topology.py:125-218`, `vibe_cading/tools/model_loader.py:33,167-196,265-274`, `vibe_cading/tools/gen_engine_api.py:59-81`, `vibe_cading/tools/engine_api/extractor.py:307-310`, `vibe_cading/geometry/solid.py:495`, `vibe_cading/mcp/{contract.py:47,62, tools.py:16,316-364,366-404,581-760,1236-1286, server.py:26,125, context.py:125}`, `tests/conftest.py:17-27`, `tests/test_tolerance_profile.py:1093-1152`, `tests/tools/test_calibrate.py:794-837,841-960,1149-1185`, `tests/test_backend_isolation.py`, `tests/mcp/{test_tools.py:22,147, test_errors.py, test_tool_contract_snapshot.py, test_stdio_smoke.py:89,104}`, `.github/workflows/{ci.yml:134-201, release.yml:101}`, `requirements-ci.txt`, `requirements-ci-build123d.txt`, `pyproject.toml:7,13`, `hatch_build.py`, `.gitignore`, `.dockerignore`, `.flake8`, `pytest.ini:3`, `docker/compose.yaml:8,55`, `.env.example:13,18,35`, `docs/{agentic-workflow.md:3, releasing.md:121}`, `vibe/templates/_template_design.md:55-56,94`, `vibe/commands/build.md`, and `vibe/skills/material-selection/` (`SKILL.md:80`, `references/materials.md:161,170`, `references/verification.md:139,153,172`).
- Verified host migration state: `/home/mchen/.config/vibe-cading/print_profiles_user.json` exists (479 bytes); `/workspaces/vibe-cading/local` does not exist.
- Verified `_xdg_user_profiles_path` has only 2 callers (`print_settings.py`, `calibrate.py`), `run_config_batch`/`--from-output` has no external test callers, and no `tmp/` scratch files were created. (No `pytest` or model builds run — pre-code design-brief review.)
