# Design: Platform Design Contract & Offline B-Rep Build Runner
<!-- Filename: 2026-12-18-platform-design-contract_design.md  (tracked in git under docs/design_plans/) -->

## Meta
- **Date**: 2026-12-18 (updated 2026-12-19 after Core ↔ Platform sync & `Apache-2.0` / PR #118 merge)
- **Requirements ref**: Locked Core ↔ Platform contract (2026-12-18/19 sync with `vibe-cading-platform`): `Apache-2.0` Core B-rep engine + open `DesignSpec` / `ToleranceProfile` / `glb.py` contract; `vibe-cading-platform` owns AI orchestration, hosted UX, and the `trimesh`/`manifold3d`/browser-WASM mesh-remix runtime.
- **Track**: Large Architectural / Shared-Contract (Track 3)
- **Pre-code independent review**: Required (Passes 1–5 completed; Pass 6 required on this revised brief before coding)
- **Human Design Gate**: Approved (`2026-12-19`, contingent on passing fresh-context pre-code review of this revised brief)
- **Platform session sync status**: **LOCKED** (2026-12-18/19 inbox exchange archived at `state/agy/done/20261219T055634.213590739Z-agy_vibe-cading-platform_daeda813.md` and `20261219T070510.325570615Z-agy_vibe-cading-platform_daeda813.md`).

---

## Objective
Define a zero-kernel, pure-stdlib **Design Contract** (`vibe_cading/design/`), a shared zero-`OCP` binary glTF 2.0 packer (`vibe_cading/geometry/glb.py`), strict/isolated profile resolution & runtime read-tracking in `vibe_cading/print_settings.py`, and an offline sandbox-ready B-rep CLI build runner (`vibe_cading/tools/design_build.py`) so creators and `vibe-cading-platform` share one unified parameter schema, `ToleranceProfile`, asset/licensing boundary, and deterministic `manifest.json` across CadQuery and `build123d` models — while keeping all shared contract and nominal constant modules 100% `OCP`-free so Platform's FastAPI host and separate mesh-remix worker can import them without pulling OpenCASCADE.

*(Scope update 2026-12-19: Previously planned PR 2–3 `vibe_cading/mesh/` (`trimesh`/`manifold3d`, `MeshModifier`, pure-mesh cutters, and `mesh` Docker stage) moved cleanly out of Core into `vibe-cading-platform` by mutual user + Platform agreement. Core retains `"mesh"` as a metadata value in `DesignMeta.backend` and `AssetRef` in `vibe_cading/design/` so Platform keeps one unified schema/manifest across B-rep and mesh-remix designs with zero mesh dependencies in Core.)*

---

## Architecture / Approach

### Approach chosen
Build cleanly on top of `main` (`47e827d`, `Apache-2.0`, `v0.7.0`, backend-neutral `vibe_cading.geometry.Solid`, zero-kernel `vibe_cading.protocols`, `vibe_cading/_user_config.py`, and `vibe_cading.print_settings`) without rewriting any existing CadQuery or `build123d` model class:

```text
  Existing / New B-Rep Generators (Core)           Platform Host & Mesh Worker (External)
  (CadQuery or build123d -> Solid)                 (FastAPI UI · trimesh/manifold3d/WASM)
                │                                                    │
                │                                    zero-OCP import of design/, print_settings,
                │                                    geometry/glb.py, lego/ & screws/ constants
                ▼                                                    │
  ┌──────────────────────────────────────────────────────────────────▼──────┐
  │                 vibe_cading/design/  (pure stdlib, zero OCP)            │
  │  ParamSpec · PresetSpec · CalloutAnchor · AssetRef · DesignMeta         │
  │  DesignSpec · DesignProtocol · AssetResolver (offline, sha256-verified) │
  │  JSON Schema 2020-12 (+ x-param-order)  +  engine_api.json v1.3         │
  └─────────────────────────────┬───────────────────────────────────────────┘
                                │
                                ▼
  ┌─────────────────────────────────────────────────────────────────────────┐
  │        vibe_cading/tools/design_build.py  (offline B-rep CLI)           │
  │  Inputs:  --design  --params  --profile  --assets  --assets-root  --out │
  │  Outputs: .stl / .glb / optional .step  +  manifest.json (v1.0)         │
  │  Zero network I/O · structured JSON errors · deterministic cache keys   │
  └─────────────────────────────────────────────────────────────────────────┘
```

#### Layer 1 — `vibe_cading/design/` (zero CAD kernel, zero `OCP`, zero `trimesh`/`manifold3d`, pure stdlib)
- **Zero external runtime dependencies** at import time (pure stdlib `dataclasses`, `typing`, `hashlib`, `json`, `math`, `os`, `re`, `pathlib`). Keeps `check_backend_isolation.py` Layer A + B green and allows Platform's FastAPI host and zero-`OCP` mesh worker to import `vibe_cading.design`, `vibe_cading.print_settings`, `vibe_cading.geometry.glb`, `vibe_cading.lego.constants`, and `vibe_cading.mechanical.screws.constants` via pinned checkout or `pip install --no-deps` without pulling OpenCASCADE (~2 GB) — while keeping a future zero-dep `vibe-cading-spec` package split effortless.
- **`ParamSpec`** declares UI-ready metadata for layman and advanced controls:
  - `name: str`, `type: Literal["float", "int", "bool", "enum", "str"]`, `default: Any`, `label: str`,
  - `unit: Literal["mm", "deg", "count", "%", "ratio"] | None = None`,
  - `min: float | None = None`, `max: float | None = None`, `step: float | None = None`,
  - `choices: tuple[Any, ...] | None = None`,
  - `choice_labels: tuple[tuple[str, str], ...] | None = None` (immutable pairs inside frozen dataclass; `.choice_labels_dict() -> dict[str, str]`; emitted as `"x-choice-labels"` in JSON Schema; valid only on `type="enum"` with keys a subset of stringified `choices`),
  - `max_length: int | None = None` (engraving/text DoS guard; valid only on `type="str"`, must be `>= 1`; enforced in `validate_params()` and emitted as JSON Schema `"maxLength"`),
  - `group: str = "General"`, `advanced: bool = False`, `description: str = ""`.
- **`PresetSpec`** declares named real-world configurations (`id`, `label`, `values: tuple[tuple[str, Any], ...]` — immutable pairs convertible via `.values_dict()`, `description: str = ""`, `recommended_profile: str | None = None`).
- **`AssetRef`** declares external upstream meshes/STEPs without committing third-party geometry:
  - `id: str`, `filename: str`, `sha256: str` (64 lowercase hex chars, mandatory for determinism), `spdx_license: str` (non-empty; accepts standard SPDX expressions and `LicenseRef-*` IDs such as `LicenseRef-MakerWorld-SDFL`, `LicenseRef-AllRightsReserved`, `LicenseRef-Unknown`), `redistribution_mode: Literal["platform_blob", "byo_file"]`, `origin_url: str | None = None`, `attribution: str = ""`, `allows_derivatives: bool | None = None`, `units: Literal["mm", "cm", "m", "in"] = "mm"`, `size_bytes: int | None = None` (`>= 0` when provided).
  - License *policy enforcement* (blocking `ND`, disallowing `visibility="hidden"` on copyleft/ShareAlike upstream, commercial print rights, upload byte/triangle caps) belongs to the Platform publish pipeline; Core validates structural completeness, preserves metadata in `manifest.json`, and enforces `sha256` / size / root containment inside `AssetResolver`.
- **`CalloutAnchor`** declares optional 3D UI parameter callout positions (`param_name`, `point: tuple[float, float, float]`, `normal: tuple[float, float, float]`, `label: str = ""`), explicitly in the **CAD Z-up mm** frame (`coordinate_frame = "cad_z_up_mm"`).
- **`DesignMeta`** captures design identity, backend, coordinate frame, and licensing metadata:
  - `slug: str` (machine/URL identifier matching `^[a-z0-9][a-z0-9_-]*$`),
  - `name: str` (human display title),
  - `version: str`, `summary: str`,
  - `backend: Literal["cadquery", "build123d", "mesh"]` (keeps `"mesh"` as a valid contract metadata value for Platform's unified schema; Core's B-rep runner rejects `backend="mesh"` with `INVALID_BACKEND`),
  - `source_license: str`, `instance_license: str`, `print_rights: Literal["personal", "commercial", "custom"]`,
  - `visibility: Literal["open", "hidden"] = "open"` (default `"open"`; Platform v1 launches with open shares + private Pro workspaces and defers hidden vaults),
  - `uses_profile: bool | None = None` (explicit UI hint; `None` = inferred from constructor/runtime),
  - `coordinate_frame: Literal["cad_z_up_mm"] = "cad_z_up_mm"` (explicitly declares Z-up mm frame for `callout_anchors` & `bbox`; `.glb` rotates Z-up → Y-up),
  - `assets: tuple[AssetRef, ...] = ()`, `default_view: str = "iso_ne"` (validated against `vibe_cading.geometry.svg.NAMED_VIEWS`), `callout_anchors: tuple[CalloutAnchor, ...] = ()`.
- **`DesignSpec` & `DesignProtocol`**:
  - Additive opt-in contract: existing 95 cataloged classes remain valid unchanged; a class becomes a Platform-ready Design by exposing a class attribute `DESIGN: DesignSpec` (or implementing `design_spec() -> DesignSpec`, checked via `get_design_spec()` in `vibe_cading/design/protocol.py`) and accepting keyword params + optional `profile: ProfileSpec = None` (+ optional `assets: Mapping[str, Path]` when `meta.assets` is non-empty).
  - `validate_params(raw: Mapping[str, Any]) -> dict[str, Any]` returns **post-default, post-coercion canonical parameter values** (keys in declared `ParamSpec` order, non-`bool` `int` coerced to `float` for `type="float"`, defaults filled in), rejecting unknown parameter keys with `ParamValidationError(..., field=key)` and guarding Python's `bool == int` collision in enum/numeric validation.
  - `to_json_schema() -> dict[str, Any]` emits JSON Schema draft 2020-12 with `"additionalProperties": False`, `"x-param-order": [p.name for p in self.params]`, `"maxLength"`, `"x-choice-labels"`, `"x-presets"`, and `"x-vibe-design"`.
- **`AssetResolver(mapping: Mapping[str, Path | str], allowed_roots: tuple[Path, ...])`**:
  - Requires non-empty `allowed_roots` (populated from repeatable `--assets-root`).
  - Rejects blank/whitespace paths, URL schemes (`://`), and `file:` URIs (`AssetPathError`).
  - For absolute paths: resolves via `os.path.realpath()` and requires containment inside at least one `real_root` via `.is_relative_to(real_root)`. For relative paths: joins against each `allowed_root`, verifies containment (`real_candidate.is_relative_to(real_root)`) against that same joined root, and checks existence across matching contained roots before failing (preventing cross-root traversal and reporting `MissingAssetError` when contained-but-nonexistent vs. `AssetPathError` when escaping or pointing to a directory).
  - Verifies `is_file()` (regular file), verifies exact `size_bytes` when declared on `AssetRef`, and verifies exact SHA-256 hex digest before returning the resolved `Path`, raising `MissingAssetError` (`MISSING_ASSET`), `AssetPathError` (`ASSET_PATH_ERROR`), or `AssetIntegrityError` (`ASSET_HASH_MISMATCH`).
- **Additive `engine_api.json` v1.3 compatibility**:
  - Extend `vibe_cading/tools/engine_api/extractor.py` (pure-stdlib AST, no untrusted code execution at publish time) to emit an **always-present** additive `"design"` key (`null` when absent or dynamically constructed, matching schema `1.1`/`1.2` always-present convention) when a class statically defines `DESIGN = DesignSpec(...)` or `DESIGN: ... = DesignSpec(...)` (supporting both `ast.Assign` and `ast.AnnAssign`), bumping `SCHEMA_VERSION` from `"1.2"` to `"1.3"`.
  - **Exact non-null wire shape for `"design"`:** matches `DesignSpec.to_dict()` — `{"meta": {slug, name, version, summary, backend, visibility, source_license, instance_license, print_rights, uses_profile, coordinate_frame, default_view, assets, callout_anchors}, "params": [...], "presets": [...]}`. `validate_engine_api.py` enforces always-present `"design"` (`dict | None`) and validates all non-null `meta` / `params` / `presets` required keys and closed-enum values.
  - Existing v1.2 fields (`module`, `name`, `fqn`, `doc`, `constructors`, `result_accessor`, `capabilities`) remain untouched; keep `validate_engine_api.py`'s `_VALID_UNIT_STRINGS = {"mm", "deg"}` unchanged for AST-inferred `params[].units` (`"count"` / `"%"` / `"ratio"` apply strictly to `design.params`). Note `tests/tools/test_engine_api_allowed_values.py:848-869` (`test_extractor_imports_are_pure_stdlib`) hard-asserts `extractor.py`'s exact import set `{"ast", "sys", "collections", "dataclasses", "pathlib"}`; keep imports within that set (or update the test explicitly if adding stdlib imports).
  - Exclude `vibe_cading/design/` from `engine_api.json`'s model-class catalog in **both** `vibe_cading/tools/gen_engine_api.py` and `vibe_cading/tools/validate_engine_api.py`, and update `tests/tools/test_engine_api_allowed_values.py:70-74` (`records` fixture `exclude`), `706-726` (`expected_record_keys` + `"1.3"`), and `768-776` (`base_rec` with `"design": None`) plus negative-control exclusion and synthetic AST `Assign`/`AnnAssign` positive-control tests.

#### Layer 2 — Shared GLB Packer (`vibe_cading/geometry/glb.py`), Strict Profile / Read-Tracker (`vibe_cading/print_settings.py`), & Offline B-Rep Runner (`vibe_cading/tools/design_build.py`)
- **Zero-`OCP` GLB packer (`vibe_cading/geometry/glb.py`):**
  - Extract pure-stdlib `pack_glb_bytes(parts: Sequence[tuple[vertices, triangles, name, rgb, cad_bbox]]) -> tuple[bytes, dict[str, Any]]` (taking pre-resolved `(r, g, b)` float 3-tuples and optional `cad_bbox: BBox | tuple[float, float, float, float, float, float] | None` — computing bounds from kept vertices when `None` for Platform mesh-worker convenience — so zero `OCP` or `model_loader` import enters `vibe_cading/geometry/`). Preserves exact CAD Z-up `(x, y, z)` → glTF Y-up `(x, z, -y)` flat-shaded conversion (skipping degenerate triangles `nlen <= 1e-12`).
  - Refactor `vibe_cading/tools/render_3d.py:pieces_to_glb_bytes()` to tessellate `Solid`s, resolve CSS color names via `model_loader.resolve_color()`, and delegate binary glTF packing to `vibe_cading.geometry.glb.pack_glb_bytes()` (zero duplication, preserving exact output & metadata shape).
- **Strict profiles, snapshot replay, & empirical read-tracking (`vibe_cading/print_settings.py`):**
  - Add `strict: bool = False` and `ignore_user_profiles: bool = False` to `get_profile()`, `resolve_profile()`, and `ignore_user_profiles: bool = False` to `_load_json_profiles()`.
  - **Preserve 0-arg `_resolve_user_file()` signature** (required by 0-arg `lambda:` monkeypatches at `tests/test_tolerance_profile.py:541` and `tests/tools/test_calibrate.py:398`):
    - Inside `_resolve_user_file()`, check `os.getenv("VIBE_IGNORE_USER_PROFILES") == "1"`; when active, return **only** explicit `VIBE_PRINT_PROFILES_USER_PATH` (if set and exists) and skip `VIBE_USER_CONFIG_DIR`, cwd `local/`, `_REPO_ROOT/local/`, `<primary>/local/`, and XDG!
    - Inside `_load_json_profiles(ignore_user_profiles=True)`, short-circuit directly to explicit `VIBE_PRINT_PROFILES_USER_PATH` without passing arguments to `_resolve_user_file()`.
  - When `strict=True`: check `if name == "": raise ValueError(...)` **before** `name = name or get_default_profile_name()`, and raise `ValueError` on unknown profile names instead of falling back to `_fallback_profile("fdm_standard")`.
  - Add **`load_profile_file(path: Path) -> ToleranceProfile`** to strictly parse a single resolved profile JSON snapshot for `--profile @/path/profile.json` (immutable `ShareSnapshot` replay). Supports two explicit layouts: (1) an **unwrapped single-profile object** (`{"name": "<str>", "free": {...}, "slip": {...}, "press": {...}}`) or (2) a **single-key profile mapping** (`{"<name>": {"free": {...}, "slip": {...}, "press": {...}}}` with `len == 1`). Does **not** delegate to lenient `_profile_from_nested()` / `_fitgrade_from_dict()` (`print_settings.py:315-352`): requires all three grade dicts (`free`, `slip`, `press`), requires finite non-`bool` `radial` & `axial` floats (optional `slot` defaulting to `0.0` when omitted, matching `print_profiles.json` `resin_precise`/`cnc`), rejects unknown/extra top-level keys or multi-key dicts, and raises `ValueError` (mapped to `UNKNOWN_PROFILE` in `design_build.py`).
  - Add **`track_profile_reads(default_profile: ToleranceProfile | None = None)`** context manager (backed by `contextvars.ContextVar`):
    - When `default_profile` is provided and code calls `get_profile(None)` (or `resolve_profile(None)`), `get_profile()` returns `default_profile` so `--profile <name>` and `--profile @/path/profile.json` propagate accurately into legacy classes lacking a `profile` constructor parameter (without mutating `PRINT_PROFILE` env or losing in-memory snapshot objects).
    - Records every `ToleranceProfile` returned by `get_profile()`; `resolve_profile()` records **only** when `isinstance(profile, ToleranceProfile)` (never double-recording when `str | None` delegates to `get_profile()`).
    - **Deterministic reconciliation rule `(passed_to_ctor, observed_reads)` → `manifest["profile"]` & `cache_key_inputs["profile_sha256"]`:**
      - Build deduplicated ordered list `applied_profiles` from `observed_reads` (preserving first-seen order by `(p.name, grades_dict(p))`), appending `passed_to_ctor` if it was passed into the constructor and not already recorded (conservative cache safety when a ctor reads `profile` attributes directly without calling `resolve_profile()`).
      - If `applied_profiles` is empty (`applied == False`): `manifest["profile"] = {"name": requested_name, "applied": False, "grades": None}` and `cache_key_inputs["profile_sha256"] = None`.
      - If `len(applied_profiles) == 1` (`p = applied_profiles[0]`): `manifest["profile"] = {"name": p.name, "applied": True, "grades": grades_dict(p)}` and `cache_key_inputs["profile_sha256"] = sha256(canonical_json(grades_dict(p)))`.
      - If `len(applied_profiles) > 1` (multi-profile models such as `MotorMountPlate`): `manifest["profile"] = {"name": applied_profiles[0].name, "applied": True, "grades": grades_dict(applied_profiles[0]), "profiles_observed": [{"name": p.name, "grades": grades_dict(p)} for p in applied_profiles]}` and `cache_key_inputs["profile_sha256"] = sha256(canonical_json([grades_dict(p) for p in applied_profiles]))`.
- **Offline Sandboxed B-Rep Runner CLI (`vibe_cading/tools/design_build.py`):**
  - Single entrypoint invoked identically by local agents, CI, and Platform B-rep sandbox workers:
    ```bash
    python3 vibe_cading/tools/design_build.py \
      --design module.path.ClassName \
      --params @/readonly/params.json \
      --profile fdm_standard \
      --assets @/readonly/assets.json \
      --assets-root /readonly/assets \
      --formats stl,glb,step \
      --out ./out_dir
    ```
  - CLI details:
    - Parses CLI args **before** importing `vibe_cading.print_settings` or `vibe_cading.lego.constants`. When `--no-user-profiles` is passed, unconditionally sets `os.environ["VIBE_ENV_PATH"] = os.devnull` and `os.environ["VIBE_IGNORE_USER_PROFILES"] = "1"` prior to those imports, restoring mutated `os.environ` keys in `try/finally` inside `main()` so in-process callers/tests never leak environment mutations.
    - `--params`, `--assets`, and `--profile` all support `@/path/file.json` (avoiding argv/`ARG_MAX`/`ps` exposure); `--params` and `--assets` also accept bare file paths (and `--params` accepts inline JSON objects for local CLI convenience).
    - `--describe`: inspects `DESIGN` or `design_spec()` via `get_design_spec()`, prints authoritative runtime `DesignSpec` JSON Schema + `DesignMeta` to stdout without running geometry; on classes lacking `DESIGN`/`design_spec()`, emits structured `INVALID_DESIGN` JSON (`{code, message, field, detail}`) to `stderr` (and writes `manifest.json` if `--out` was supplied) and exits non-zero.
    - `--strict-profile`: validates the requested profile upfront even on legacy classes lacking a `profile` param, failing with `UNKNOWN_PROFILE` on `""`, unknown names, or invalid `@/path/profile.json`; if valid and the class accepts no `profile` and reads no profile internally during build, succeeds with `profile.applied = false` and `profile_sha256 = null`.
    - `--allow-legacy`: opts into running legacy classes without `DESIGN`, inspecting constructor signatures via `inspect.signature`; excludes `profile` and `assets` from `params_canonical_sha256`, uses `allow_nan=False` in canonical JSON hashing, and populates legacy `manifest["design"]` fallback fields (`fqn`, `slug` derived from class name, `name=cls.__name__`, `version=vibe_cading.__version__`, `backend` inferred from active module, `visibility="open"`, `source_license="Apache-2.0"`, `instance_license="Apache-2.0"`, `print_rights="commercial"`, `uses_profile=profile_applied`, `assets=[]`).
    - `--assets-root`: repeatable flag (`action="append"`) populating `AssetResolver.allowed_roots`. When `meta.assets` is non-empty: missing `--assets` or missing asset ID raises `MISSING_ASSET`, missing `--assets-root` raises `ASSET_PATH_ERROR`, verified assets are passed as `assets: dict[str, Path]` when the constructor accepts `assets` (or `**kwargs`) — otherwise fails with `INVALID_DESIGN`.
    - `backend="mesh"`: rejected cleanly with `INVALID_BACKEND` (mesh execution is owned by Platform's separate mesh worker).
  - **Strictly offline / zero network I/O** during execution.
  - **Formats, watertightness gate, & thumbnails:**
    - `.glb` via `vibe_cading.geometry.glb.pack_glb_bytes()` (note: degenerate triangles `nlen <= 1e-12` are dropped during GLB packing, so `manifest.json` `geometry.triangle_count` from raw `Solid.tessellate()` may slightly exceed GLB triangle count).
    - `.stl` and `.step` via `vibe_cading.geometry.io` / `Solid.export_stl()` / `Solid.export_step()`.
    - `.3mf` on B-rep returns structured `FORMAT_UNSUPPORTED` error in `manifest.json` and exits non-zero (deferred past this PR per Platform confirmation).
    - **Watertightness gate:** if the per-shell `ShapeAnalysis_Shell` check returns `False`, `design_build.py` records `NON_WATERTIGHT_OUTPUT` in `manifest["errors"]`, sets `status = "error"`, preserves any written diagnostic artifacts, and exits non-zero (preventing non-watertight solids from silently shipping as printable artifacts).
    - Thumbnails: hybrid off hot build path (Platform renders interactive thumbnails client-side from `.glb` using `default_view`; Core's `render_png.py` remains available as optional headless path for seeded catalog & OG cards).
  - **Per-shell B-rep `is_watertight` check** (live-verified on OCP 7.9 across 15 shapes):
    - Enumerate `TopAbs_SHELL` via `TopExp_Explorer(shape, TopAbs_SHELL)` and return `None` (`null` in JSON) if `shape.IsNull()` or zero shells exist (e.g., `Solid.empty()` or single loose face);
    - Return `False` if `TopExp_Explorer(shape, TopAbs_FACE, TopAbs_SHELL).More()` finds loose faces outside shells;
    - For each shell, cast `sh = TopoDS.Shell_s(exp.Current())`, instantiate a fresh `OCP.ShapeAnalysis.ShapeAnalysis_Shell()`, and require `BRep_Tool.IsClosed_s(sh) and not sa.CheckOrientedShells(sh, True, True) and not sa.HasFreeEdges() and not sa.HasBadEdges()`.
  - **Deterministic `manifest.json` (`manifest_version: "1.0"`):**
    - `manifest_version`: `"1.0"` (distinct from `engine_api.json` `schema_version` and MCP `TOOL_CONTRACT_VERSION`),
    - `status`: `"ok" | "error"`,
    - `engine_version`: `vibe_cading.__version__`,
    - `engine_commit_sha`: `vibe_cading.__commit__`,
    - `coordinate_frame`: `"cad_z_up_mm"`,
    - `design`: `{fqn, slug, name, version, backend, visibility, source_license, instance_license, print_rights, uses_profile, assets}`,
    - `profile`: `{name, applied, grades}` (+ optional `profiles_observed` when `> 1` distinct profiles are read),
    - `cache_key_inputs`: `{params_canonical_sha256, profile_sha256, assets_sha256, engine_version, engine_commit_sha, kernel_versions}` (`params_canonical_sha256` hashes post-default, post-coercion canonical JSON with `allow_nan=False`; `profile_sha256` follows the deterministic reconciliation rule above; `assets_sha256` is `null` when `meta.assets` is empty else `sha256(canonical_json([{"id": a.id, "sha256": a.sha256, "units": a.units} for a in sorted(meta.assets, key=lambda x: x.id)]))`; `kernel_versions` queries only already-loaded active backend packages via `importlib.metadata` so isolation stays clean; Platform folds in `design_sha` + worker digest externally),
    - `geometry`: `{bbox, volume_mm3, is_watertight, solid_count, component_count: null, triangle_count, default_view, callout_anchors}`,
    - `parts`: `null` (reserved optional `list | None` for future multi-part assembly output),
    - `artifacts`: `{format: {path, bytes, sha256}}` where `path` is **relative to `--out`**,
    - `errors`: list of `{code, message, field, detail}` (`field` highlights the failing param name on `INVALID_PARAM`, `null` otherwise; Platform strips `detail` before returning to end users).
  - Deliberately defines zero public CAD model classes in `design_build.py` (matching `render_3d.py` / `check_backend_isolation.py`).

#### Layer 3 — Zero-`OCP` Isolation & Nominal Dimension Table Seams (`check_backend_isolation.py`)
- Preserve and CI-enforce both Platform boundary seams in `vibe_cading/tools/check_backend_isolation.py`:
  1. **Zero-`OCP` shared contract (Layer B leaf coverage):** add `"vibe_cading/design"` to `_SCAN_DIRS` and explicitly add `"vibe_cading.design"`, `"vibe_cading.design.schema"`, `"vibe_cading.design.assets"`, `"vibe_cading.design.protocol"`, `"vibe_cading.geometry.glb"`, and `"vibe_cading.tools.design_build"` to `LAYER_B_MODULES` so PEP 562 laziness in `design/__init__.py` never hides a leaf import.
  2. **Zero-`OCP` static AST guard (`_STRICT_ZERO_OCP_PATHS`):** add a dedicated Layer A static AST pass rejecting **`OCP`**, **`trimesh`**, and **`manifold3d`** (in addition to `cadquery`/`build123d`, top-level **and** function-local!) across every strictly zero-`OCP` module: `vibe_cading/design/` (all files), `vibe_cading/geometry/glb.py`, `vibe_cading/print_settings.py`, `vibe_cading/lego/constants.py`, and `vibe_cading/mechanical/screws/constants.py`.
  3. **Zero-`OCP` nominal dimension tables:** `"vibe_cading/mechanical/screws/constants.py"` is already CI-guarded; add `"vibe_cading/lego/constants.py"` to `_SINGLE_FILES` and `"vibe_cading.lego.constants"` to `LAYER_B_MODULES` (noting `vibe_cading/lego/__init__.py` is already empty/lazy). *(Extracting nut/insert/bearing tables out of CadQuery-importing `inserts.py`/`nuts/metric.py`/`bearings.py` into pure-data `constants.py` modules is deferred to a small follow-up if/when Platform's pure-mesh cutters consume them directly.)*

### Coordinate system
- All `Solid`, `BBox`, and `callout_anchors` coordinates are in **millimeters (mm)**, right-handed **Z-up** CAD frame (`coordinate_frame = "cad_z_up_mm"`), with **print bed at `Z = 0`** (`zmin == 0.0`) unless explicitly documented otherwise.
- When exporting `.glb`, Y-up conversion (`(x, y, z) -> (x, z, -y)`) runs exclusively through `vibe_cading/geometry/glb.py:pack_glb_bytes()` so web previews (`Three.js`) and Core tools (`render_3d.py`, `design_build.py`) agree identically on `NAMED_VIEWS`.

### Visual contract (optional)
- N/A — software architecture & shared-contract PR (zero physical model geometry changed; existing `visual_contracts.toml` entries verified unchanged in CI).

### Alternatives rejected
- **Embedding `trimesh`/`manifold3d` (`vibe_cading/mesh/`) inside Core:** Rejected (2026-12-19 user + Platform decision) — creates a disjoint parallel geometry API (`Solid` vs. `Mesh`), duplicates calibrated cutters, forces `--no-deps` packaging workarounds against `dependencies = ["cadquery"]`, and browser WASM (`manifold-3d` JS/WASM) lives in Platform anyway. Platform owns the mesh-remix runtime while consuming Core's zero-`OCP` `design/` contract, `ToleranceProfile`, `glb.py`, and nominal constants.
- **Requiring Pydantic as a hard dependency in `vibe_cading/design/`:** Rejected — adds transitive runtime deps (`pydantic_core`) to minimal installs; pure stdlib dataclasses emit standard JSON Schema 2020-12 cleanly and keep static AST extraction dependency-free.
- **Allowing live URL fetches inside `design_build.py` / `AssetResolver`:** Rejected — violates sandbox network isolation, breaks reproducibility on URL rot/bot walls, and prevents deterministic cache keying.
- **Rewriting existing 95 cataloged classes (`engine_api.json` v1.2) onto a new base class:** Rejected — high churn, zero gain. Opt-in `DESIGN: DesignSpec` metadata + additive `engine_api.json` v1.3 wraps existing classes untouched.
- **Inferring `profile.applied` from `inspect.signature` alone:** Rejected — a legacy class lacking a `profile` constructor parameter can still call `get_profile()` internally; runtime `track_profile_reads()` guarantees `profile.applied == False` iff zero profile was passed or read.

---

## Dimension Table
Not applicable (software architecture & contract brief; concrete tolerance dimensions always come from `vibe_cading/print_settings.py` / `vibe_cading/print_profiles.json` — zero magic clearance literals).

---

## Special Considerations
- **Licensing (`Apache-2.0`):** PR #117 (`47e827d`) transitioned `vibe-cading` to `Apache-2.0`. All new `.py` files carry `# SPDX-License-Identifier: Apache-2.0` within the top 5 lines (CI-enforced by `vibe_cading/tools/check_license_headers.py`).
- **Security / Sandbox:** `design_build.py` performs zero network calls; `AssetResolver` enforces symlink-safe `os.path.realpath()` containment inside declared `--assets-root` directories, regular-file checks, optional byte-size checks, and mandatory `sha256` verification. Running untrusted creator code still requires OS-level container/microVM isolation provided by Platform — Core enforces offline determinism, not process sandboxing.
- **DfAM / Tolerance Integrity:** `ToleranceProfile` stays the single source of truth for clearances (`free` / `slip` / `press` × `radial` / `axial` / `slot`). Layman UIs select a profile preset or snapshot, never raw clearance floats.
- **Dual-Lens Check (Maintainer vs. Contributor Locality):** `DesignProtocol` and `DesignSpec` are thin pure-stdlib contracts so external creators declare minimal opt-in metadata without inheriting heavy framework state, while internal tools (`design_build.py`, `gen_engine_api.py`, `check_backend_isolation.py`) and Platform share one clean boundary.

---

## Data & Interface Contracts

### `vibe_cading/design/`
```python
@dataclass(frozen=True, slots=True)
class ParamSpec:
    name: str
    type: Literal["float", "int", "bool", "enum", "str"]
    default: Any
    label: str
    unit: Literal["mm", "deg", "count", "%", "ratio"] | None = None
    min: float | None = None
    max: float | None = None
    step: float | None = None
    choices: tuple[Any, ...] | None = None
    choice_labels: tuple[tuple[str, str], ...] | None = None
    max_length: int | None = None
    group: str = "General"
    advanced: bool = False
    description: str = ""

    def choice_labels_dict(self) -> dict[str, str]: ...

@dataclass(frozen=True, slots=True)
class AssetRef:
    id: str
    filename: str
    sha256: str                                         # 64 lowercase hex chars
    spdx_license: str                                   # SPDX or LicenseRef-*
    redistribution_mode: Literal["platform_blob", "byo_file"]
    origin_url: str | None = None
    attribution: str = ""
    allows_derivatives: bool | None = None
    units: Literal["mm", "cm", "m", "in"] = "mm"
    size_bytes: int | None = None

@dataclass(frozen=True, slots=True)
class CalloutAnchor:
    param_name: str
    point: tuple[float, float, float]                   # CAD Z-up mm
    normal: tuple[float, float, float]                  # non-zero vector
    label: str = ""

@dataclass(frozen=True, slots=True)
class PresetSpec:
    id: str
    label: str
    values: tuple[tuple[str, Any], ...]                 # immutable pairs
    description: str = ""
    recommended_profile: str | None = None

    def values_dict(self) -> dict[str, Any]:
        return dict(self.values)

@dataclass(frozen=True, slots=True)
class DesignMeta:
    slug: str                                           # ^[a-z0-9][a-z0-9_-]*$
    name: str                                           # human display title
    version: str
    summary: str
    backend: Literal["cadquery", "build123d", "mesh"]
    source_license: str
    instance_license: str
    print_rights: Literal["personal", "commercial", "custom"]
    visibility: Literal["open", "hidden"] = "open"
    uses_profile: bool | None = None
    coordinate_frame: Literal["cad_z_up_mm"] = "cad_z_up_mm"
    assets: tuple[AssetRef, ...] = ()
    default_view: str = "iso_ne"
    callout_anchors: tuple[CalloutAnchor, ...] = ()

@dataclass(frozen=True, slots=True)
class DesignSpec:
    meta: DesignMeta
    params: tuple[ParamSpec, ...]
    presets: tuple[PresetSpec, ...] = ()
    def validate_params(self, raw: Mapping[str, Any]) -> dict[str, Any]: ...
    def to_json_schema(self) -> dict[str, Any]: ...
    def to_dict(self) -> dict[str, Any]: ...


@runtime_checkable
class DesignProtocol(Protocol):
    """Opt-in protocol for Platform-ready CAD classes (``vibe_cading/design/protocol.py``).

    Implementing classes declare ``DESIGN: DesignSpec`` (or ``@classmethod def design_spec(cls) -> DesignSpec``)
    and expose geometry via ``.solid``, ``.to_cutter(...)``, or ``.male(...)``.
    """
    DESIGN: DesignSpec


def get_design_spec(target: Any) -> DesignSpec | None:
    """Return the validated ``DesignSpec`` from a class/instance's ``DESIGN`` attr or ``design_spec()``."""
    ...
```
Invariants:
- `ParamSpec.default` passes its own `type`/`min`/`max`/`choices`/`max_length` validation at construction (fail-fast `ValueError`): explicitly reject `bool` where `type="int"`/`"float"` (and guard Python's `bool == int` collision in enum membership and bounds), accept non-`bool` `int` for `type="float"` (coerced to `float`), require non-empty `choices` for `type="enum"` and reject non-`None` `choices` on non-`enum` types, reject `choice_labels` on non-`enum` or with duplicate/unknown keys outside `choices`, reject `max_length` on non-`str` or `max_length <= 0`, reject `min`/`max`/`step` on non-numeric types (`bool`, `str`, `enum`), and reject `min > max`, `step <= 0`, or non-finite floats (`not math.isfinite(x)`). `validate_params(raw)` rejects unknown parameter keys with `ParamValidationError(..., field=key)`; `to_json_schema()` emits `"additionalProperties": False` and `"x-choice-labels"`. `PresetSpec` rejects duplicate keys; `DesignSpec` rejects duplicate param/preset/asset IDs, unknown preset param keys, and invalid preset values.
- `AssetRef.sha256` matches `^[0-9a-f]{64}$`; `spdx_license` is non-empty (accepts `LicenseRef-*`); `size_bytes` if set is non-negative `int` (not `bool`).
- `DesignMeta.slug` matches `^[a-z0-9][a-z0-9_-]*$`; `default_view` exists in `NAMED_VIEWS`.
- `CalloutAnchor.param_name` exists in `DesignSpec.params`; `point` and `normal` are finite 3-tuples with non-zero `normal`.
- `AssetResolver(mapping, allowed_roots).resolve(asset_ref)` requires non-empty `allowed_roots`, rejects blank/whitespace paths, URL schemes (`://`), and `file:` URIs (`AssetPathError`), verifies per-root `os.path.realpath()` containment (`real_candidate.is_relative_to(real_root)`), raises `MissingAssetError` (`MISSING_ASSET`) for contained-but-nonexistent paths vs. `AssetPathError` (`ASSET_PATH_ERROR`) for directories/escapes/URLs, verifies `size_bytes` if declared, and verifies exact SHA-256 hex digest (`AssetIntegrityError` / `ASSET_HASH_MISMATCH`).
- **Asset injection & `assets_sha256`:** when `meta.assets` is non-empty, `design_build.py` resolves every declared `AssetRef` via `AssetResolver` into `dict[str, Path]` and passes `assets=resolved_assets` to constructors accepting `assets` or `**kwargs` (failing with `INVALID_DESIGN` if unaccepted, `MISSING_ASSET` if `--assets` or an ID is missing, `ASSET_PATH_ERROR` if `--assets-root` is missing). `cache_key_inputs["assets_sha256"]` is `None` when `meta.assets` is empty, else `sha256(canonical_json([{"id": a.id, "sha256": a.sha256, "units": a.units} for a in sorted(meta.assets, key=lambda x: x.id)]))`.

### `engine_api.json` v1.3 `"design"` Wire Contract
- Every class record in `engine_api.json` carries an always-present `"design"` key (`null` when absent or dynamically evaluated).
- When statically extracted from `ast.Assign` (`DESIGN = DesignSpec(...)`) or `ast.AnnAssign` (`DESIGN: ClassVar[DesignSpec] = DesignSpec(...)`), `"design"` has the exact JSON dict shape of `DesignSpec.to_dict()` (`{"meta": {...}, "params": [...], "presets": [...]}`).
- `validate_engine_api.py` enforces `"design" in record`, requires `record["design"] is None` or a valid dict with `meta` (`slug`, `name`, `version`, `summary`, valid `backend`, `visibility`, `source_license`, `instance_license`, `print_rights`, `coordinate_frame == "cad_z_up_mm"`, `assets`, `callout_anchors`), `params` (valid `name`, `type`, `label`, `unit`), and `presets` (valid `id`, `label`, `values` dict).

### Structured Error Codes (`design_build.py` `manifest.json` `{code, message, field, detail}`)
`INVALID_PARAM`, `INVALID_DESIGN`, `UNKNOWN_PROFILE`, `MISSING_ASSET`, `ASSET_PATH_ERROR`, `ASSET_HASH_MISMATCH`, `ASSET_FORMAT_UNSUPPORTED`, `INVALID_BACKEND`, `GEOMETRY_ERROR`, `NON_WATERTIGHT_INPUT`, `NON_WATERTIGHT_OUTPUT`, `FORMAT_UNSUPPORTED`, `LIMIT_EXCEEDED`.

---

## Implementation Plan (Single Cohesive PR)

- [x] **T1** — Create `vibe_cading/design/` (`__init__.py` PEP 562 lazy, `schema.py`, `assets.py`, `protocol.py` incl. `DesignProtocol` & `get_design_spec()`) with `# SPDX-License-Identifier: Apache-2.0` headers, zero external deps, full invariants (`bool` vs `int` + enum `bool==int` guard, `int`→`float` coercion, unknown-key rejection, `additionalProperties: False`, `enum` `choices` + `choice_labels` → `"x-choice-labels"`, `str` `max_length`, flexible `unit`, `x-param-order`, `DesignMeta.slug`/`uses_profile`/`coordinate_frame`, `AssetRef` `LicenseRef-*`/`units`/`size_bytes`, `AssetResolver` per-root `os.path.realpath()` containment + blank/`://`/`file:` rejection + `MissingAssetError` vs `AssetPathError` + size/sha256 verification, `ParamValidationError.field`).
- [x] **T2** — Extract pure-stdlib `pack_glb_bytes()` (accepting pre-resolved `(r, g, b)` float 3-tuples and optional `cad_bbox: BBox | 6-tuple | None`) into `vibe_cading/geometry/glb.py` (zero `OCP`, zero `model_loader`, zero `sys.path` mutation; update `vibe_cading/tools/render_3d.py` to delegate packing to it while keeping `resolve_color()` in `render_3d.py`).
- [x] **T3** — Extend `vibe_cading/print_settings.py`: add `strict: bool = False` and `ignore_user_profiles: bool = False` to `get_profile()`, `resolve_profile()`, and `_load_json_profiles()` (keeping `_resolve_user_file()` strictly 0-arg and consulting `VIBE_IGNORE_USER_PROFILES=1` to preserve monkeypatches at `tests/test_tolerance_profile.py:541` & `tests/tools/test_calibrate.py:398`; checking `if strict and name == ""` before `get_default_profile_name()`), add strict `load_profile_file(path)` for `@/path/profile.json` replay (unwrapped single-profile object or single-key mapping, finite non-`bool` grades, no lenient fallback), and add `track_profile_reads(default_profile=None)` context manager (with active default override + non-double-recording read tracker).
- [x] **T4** — Implement `vibe_cading/tools/design_build.py` (parsing CLI args **before** importing `print_settings` / `lego.constants` and unconditionally setting `VIBE_ENV_PATH=os.devnull` + `VIBE_IGNORE_USER_PROFILES=1` under `--no-user-profiles` with `try/finally` env restoration; supporting `@/path/file.json` on `--params`/`--profile`/`--assets`, `--describe`, `--strict-profile`, `--allow-legacy`, repeatable `--assets-root`, asset injection & `assets_sha256`, CadQuery/`build123d` dispatch via `model_loader`, `backend="mesh"` → `INVALID_BACKEND`, per-shell `ShapeAnalysis_Shell` `is_watertight` with explicit `TopoDS.Shell_s` and `NON_WATERTIGHT_OUTPUT` error gate, B-rep `.3mf` → `FORMAT_UNSUPPORTED` with non-zero exit, deterministic `manifest.json` v1.0 with `status`, `engine_commit_sha`, `coordinate_frame`, `parts: null`, relative artifact paths, empirical `profile` / `profile_sha256` reconciliation incl. multi-profile models, post-default/post-coercion `params_canonical_sha256` with `allow_nan=False`, `kernel_versions`, and `{code, message, field, detail}` errors).
- [x] **T5** — Extend `vibe_cading/tools/check_backend_isolation.py` (Layer A + Layer B) to cover `vibe_cading/design/` (incl. leaf modules `vibe_cading.design.{schema,assets,protocol}` in `LAYER_B_MODULES`), `vibe_cading/geometry/glb.py`, `vibe_cading/lego/constants.py`, and `vibe_cading/tools/design_build.py`, plus a strict static AST guard rejecting `OCP`, `trimesh`, and `manifold3d` (top-level and local) across `vibe_cading/design/`, `vibe_cading/geometry/glb.py`, `vibe_cading/print_settings.py`, `vibe_cading/lego/constants.py`, and `vibe_cading/mechanical/screws/constants.py`. Exclude `vibe_cading/design/` in both `gen_engine_api.py` and `validate_engine_api.py`.
- [x] **T6** — Add additive always-present `"design"` metadata extraction (`null` when absent/dynamic; supporting both `ast.Assign` and `ast.AnnAssign`; Schema `1.3`) in `vibe_cading/tools/engine_api/extractor.py` + update `validate_engine_api.py` (validating `"design"` key & non-null structure), update `tests/tools/test_engine_api_allowed_values.py` (`records` fixture `exclude` at lines `70-74`, exact key sets & `"1.3"` at lines `706-726`, `base_rec` at lines `768-776`, negative-control `vibe_cading.design.*` exclusion, synthetic `Assign`/`AnnAssign` positive-control extraction + validator rejection tests, and `test_extractor_imports_are_pure_stdlib` at lines `848-869` if needed), and regenerate `vibe_cading/engine_api.json` (`gen_engine_api.py --check`).
- [x] **T7** — Add unit tests (`tests/design/test_schema.py`, `tests/design/test_asset_resolver.py`, `tests/geometry/test_glb.py`, `tests/tools/test_design_build.py` with `pytest.importorskip` backend gating, dedicated `DESIGN`-bearing fixture class with assets, `--profile @file.json`, runtime `profile.applied` read-tracker verification for single- and multi-profile legacy models, raw `BRep_Builder.Add()` reversed-face negative control for `is_watertight` + `NON_WATERTIGHT_OUTPUT` gate, and subprocess `--no-user-profiles` isolation test, plus planted-`OCP` negative control in `tests/test_backend_isolation.py`), register the new backend-neutral test files in `.github/workflows/ci.yml` `test-build123d` (lines `172-184`), refresh `docs/print-tolerances.md` line anchors (`#L689`), bump `pyproject.toml` version `0.7.0` → `0.7.1`, and add a `CHANGELOG.md` entry under `## [Unreleased]`.

---

## Tests

| # | Test description | Expected assertion, falsifier & positive control | File / location |
|---|---|---|---|
| 1 | `ParamSpec` / `DesignSpec` invariant validation, coercion & JSON Schema 2020-12 | Valid specs round-trip to draft 2020-12 schema with `additionalProperties: False`, `x-param-order`, `min`/`max`/`step`/`unit` (incl. `%`/`ratio`), `maxLength`, `x-choice-labels`; `validate_params()` populates defaults, coerces `int`→`float`, and rejects unknown keys with `.field`; invalid specs/params fail loudly (`bool` for `int`/`float` and `enum` `bool==int` trap, missing `enum` `choices` or `choices` on non-`enum`, `choice_labels` with unknown key, `max_length` exceeded or `<= 0`, bounds on `bool`/`str`/`enum`, bad `slug`, bad `default_view`, bad `sha256`, negative `size_bytes`, dangling `CalloutAnchor.param_name`). | `tests/design/test_schema.py` |
| 2 | `AssetResolver` offline integrity, `LicenseRef-*`, multi-root, size & `realpath()` containment | Valid regular file under `allowed_roots` (incl. multi-root relative lookup) with matching `size_bytes` and `sha256` resolves path; `LicenseRef-MakerWorld-SDFL` accepted; tampered 1-byte file or wrong `size_bytes` raises `ASSET_HASH_MISMATCH`; missing contained file raises `MISSING_ASSET`; blank path, directory path, URL (`://`), `file:` URI, `..` traversal, or symlink escaping `allowed_roots` raises `ASSET_PATH_ERROR`. Positive control: valid temp file passes immediately before tampered/escaped copy fails. | `tests/design/test_asset_resolver.py` |
| 3 | Pure-stdlib `vibe_cading/geometry/glb.py:pack_glb_bytes()` parity & zero-`OCP` | Packs triangle mesh (with explicit `BBox`, 6-tuple, and `cad_bbox=None`) to valid glTF 2.0 binary (`glTF` magic, Y-up transform `(x, z, -y)`, degenerate triangle skip) with zero `OCP`/`cadquery`/`build123d` imported; matches `render_3d.pieces_to_glb_bytes()` regression tests (`tests/tools/test_render_3d.py`). Falsifier: corrupt GLB header, wrong axis sign, or leaked `OCP` import. | `tests/geometry/test_glb.py` |
| 4 | `print_settings.py` strict mode, strict `@profile.json`, `--no-user-profiles` & `track_profile_reads(default_profile=...)` | `get_profile("", strict=True)` and `get_profile("nonexistent", strict=True)` raise `ValueError`; `load_profile_file()` parses unwrapped and single-key snapshots (incl. omitted `slot` defaulting to `0.0`) and rejects missing grades, `bool`, `NaN`/`Inf`, and multi-key dicts; `ignore_user_profiles=True` / `VIBE_IGNORE_USER_PROFILES=1` skips `local/` & XDG while honoring explicit `VIBE_PRINT_PROFILES_USER_PATH`; `track_profile_reads(default_profile=...)` propagates `@profile.json` / named profile to `get_profile(None)` without double-recording and captures multi-profile reads; existing 0-arg `_resolve_user_file` monkeypatch tests (`test_tolerance_profile.py:541`, `test_calibrate.py:398`) remain green. | `tests/test_tolerance_profile.py` / `tests/tools/test_design_build.py` |
| 5 | `design_build.py` end-to-end B-rep build, `--describe`, asset injection, cache keys & `is_watertight` controls (backend-gated via `pytest.importorskip`) | CadQuery `test` job (`pytest.importorskip("cadquery")`) runs `SpurGear` (`--allow-legacy`, `@params.json`, `--formats stl,glb,step`, asserts `manifest_version == "1.0"`, `status == "ok"`, relative `artifacts[fmt].path`, `profile.applied == False`, `profile_sha256 is None`, `assets_sha256 is None`, `is_watertight == True`, `parts is None`) + single-profile internal-reader legacy class (proving `--profile @snapshot.json` propagates and sets `profile.applied == True`) + multi-profile legacy class (proving `profiles_observed` & multi-profile `profile_sha256`) + `--formats 3mf` (`FORMAT_UNSUPPORTED`, exit != 0) + `--strict-profile` with unknown/`""`/malformed `@bad.json` (`UNKNOWN_PROFILE`, exit != 0) + `is_watertight` controls (closed box → `True`, open 5-face shell → `False`, loose-face compound → `False`, raw unsewn `BRep_Builder.Add()` reversed-face shell → `False` + `NON_WATERTIGHT_OUTPUT` error gate, single loose face & `Solid.empty()` → `None`). Zero-CadQuery `test-build123d` job (`pytest.importorskip("build123d")`, registered in `ci.yml:172-184`) runs `CableClip` (`--allow-legacy`, `--formats stl,glb,step`, asserts `profile.applied == True`, non-null `profile_sha256`, `is_watertight == True`, matching SHA-256). Backend-free dedicated `DESIGN` fixtures verify `--describe` (JSON Schema + `x-param-order`), canonical post-default `params_canonical_sha256` parity (`{}` == explicit defaults), asset injection + `assets_sha256` (plus missing `--assets` / `--assets-root` errors), `backend="mesh"` → `INVALID_BACKEND`, invalid param → `INVALID_PARAM` with `.field`, and fresh-subprocess `--no-user-profiles` ignoring planted `local/print_profiles_user.json` + `.env`. | `tests/tools/test_design_build.py` |
| 6 | Backend isolation (incl. strict zero-`OCP` AST guard) & `engine_api.json` v1.3 | Fresh-subprocess Layer B test asserts zero `cadquery`, `build123d`, or `OCP` in `sys.modules` on `vibe_cading.design`, `vibe_cading.design.{schema,assets,protocol}`, `vibe_cading.geometry.glb`, `vibe_cading.lego.constants`, `vibe_cading.mechanical.screws.constants`, and `vibe_cading.tools.design_build`; strict AST guard rejects planted `OCP`, `trimesh`, and `manifold3d` (top-level and local) in zero-`OCP` modules (positive-control test in `tests/test_backend_isolation.py`); `gen_engine_api.py --check` & `validate_engine_api.py` pass at schema `1.3` with zero `vibe_cading.design.*` leaks, synthetic `ast.Assign` + `ast.AnnAssign` `DESIGN` extraction positive controls, and negative validator tests. | `tests/test_backend_isolation.py`, `tests/tools/test_engine_api_allowed_values.py` |
| 7 | Representative-scale full CI gate (pre-merge) | `flake8 .`, `check_license_headers.py`, `check_backend_isolation.py`, `check_mcp_import_isolation.py`, `check_no_main_blocks.py`, `check_dead_code.py`, `gen_engine_api.py --check`, `validate_engine_api.py`, `check_doc_links.py`, `pytest tests/` (including `tests/test_topology.py`), `check_visual_contract_freshness.py`, and GitHub Actions `ci/test-build123d` all pass green. | `.github/workflows/ci.yml` |

---

## Success Criteria
1. Creators and `vibe-cading-platform` can describe both B-rep generators (`cadquery`/`build123d`) and external mesh remixes (`mesh` metadata) with one pure-stdlib `DesignSpec` emitting valid JSON Schema 2020-12 (`x-param-order`, `maxLength`, `x-choice-labels`, `AssetRef`, `CalloutAnchor`).
2. `vibe_cading/tools/design_build.py` runs strictly offline, produces reproducible `manifest.json` (`manifest_version: "1.0"`, relative paths, empirical `profile.applied` / `profile_sha256`, post-default/post-coercion `params_canonical_sha256`, `engine_commit_sha`, `kernel_versions`) + `.stl`/`.glb`/`.step`, supports `@/path/file.json` (including `--profile @snapshot.json`), and shares `vibe_cading/geometry/glb.py:pack_glb_bytes()` with `render_3d.py`.
3. `vibe_cading/__init__.py`, `vibe_cading/design/`, `vibe_cading/print_settings.py`, `vibe_cading/geometry/glb.py`, `vibe_cading/lego/constants.py`, and `vibe_cading/mechanical/screws/constants.py` import with zero `OCP`/`cadquery`/`build123d` modules loaded (CI-enforced).
4. Zero regressions in the 95 cataloged classes (`engine_api.json` v1.3), `tests/test_topology.py`, `check_backend_isolation.py`, `validate_engine_api.py`, or zero-CadQuery `test-build123d` CI.

---

## Out of Scope
- Mesh/STL remix runtime (`trimesh`/`manifold3d`/browser-WASM `MeshModifier`, pure-mesh cutters, `mesh` Docker stage) — owned by `vibe-cading-platform`.
- Platform web UI, auth, billing, AI orchestration, R2 storage, CDN, and OS/microVM sandboxing (owned by `vibe-cading-platform`).
- B-rep `.3mf` export (deferred past this PR; returns `FORMAT_UNSUPPORTED`).
- Extracting nut/insert/bearing dimension tables out of CadQuery-importing modules (optional future follow-up when Platform pure-mesh cutters consume them).
- Changing existing model classes' constructor signatures or removing CadQuery.

---

## Known Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Legacy class without `profile` param reads `get_profile()` internally, poisoning cache if `profile.applied` were `False` | Runtime `track_profile_reads()` context manager in `print_settings.py` hooks `get_profile()`/`resolve_profile()` so `profile.applied == False` & `profile_sha256 == None` hold **iff** no profile was passed or read during build. |
| 0-arg monkeypatches on `print_settings._resolve_user_file` (`tests/test_tolerance_profile.py:541`, `tests/tools/test_calibrate.py:398`) break if signature changes | Keep `_resolve_user_file()` strictly 0-arg; read `VIBE_IGNORE_USER_PROFILES=1` inside `_resolve_user_file()` and short-circuit inside `_load_json_profiles(ignore_user_profiles=True)`. |
| `engine_api.json` AST extractor cannot evaluate dynamic `DESIGN` expressions | Keep `DESIGN` extraction strictly static-literal/dataclass-call best-effort (`null` when dynamic/absent); runtime `design_build.py --describe` emits authoritative JSON Schema inside sandbox. |
| Ambient host `.env` or `local/print_profiles_user.json` leaks into sandbox builds | `design_build.py` parses `--no-user-profiles` **before** importing `print_settings` / `lego.constants` and unconditionally sets `VIBE_ENV_PATH=os.devnull` and `VIBE_IGNORE_USER_PROFILES=1`. |

---

## Decisions & Notes (Locked With Platform 2026-12-18/19)
1. **Execution split & cache key:** `open`+`mesh` → Platform WASM; `hidden`/B-rep → offline server sandbox. `params_canonical_sha256` hashes post-default, post-coercion canonical JSON; `profile_sha256` is `null` iff `profile.applied == False` (empirically guaranteed via `track_profile_reads()`); `cache_key_inputs` includes `engine_version`, `engine_commit_sha`, and active `kernel_versions`.
2. **`DesignSpec` / `ParamSpec` / CLI / Errors:** Added `ParamSpec.choice_labels`, `ParamSpec.max_length`, flexible `unit` (`%`, `ratio`), `x-param-order`, `DesignMeta.slug` vs. `name`, `uses_profile`, `coordinate_frame="cad_z_up_mm"`, default `visibility="open"`, `@/path/file.json` CLI args, `{code, message, field, detail}`, `ASSET_FORMAT_UNSUPPORTED`, and `LIMIT_EXCEEDED`.
3. **`AssetRef` & license boundary:** Added `LicenseRef-*`, `os.path.realpath()` containment, optional `units` (`mm|cm|m|in`, default `mm`), and `size_bytes`.
4. **Outputs, `manifest.json`, & thumbnails:** Top-level `manifest_version: "1.0"`, `status: "ok"|"error"`, `engine_commit_sha`, relative `artifacts[fmt].path`, `coordinate_frame: "cad_z_up_mm"`, reserved `parts: list|None`; hybrid thumbnails (client `.glb` + optional Core `render_png.py`); B-rep `.3mf` deferred (`FORMAT_UNSUPPORTED`).
5. **Strict profile flags:** `--strict-profile` + `--no-user-profiles` + `--profile @/path/profile.json` snapshot replay.
6. **Licensing & scope:** Core is `Apache-2.0` (`47e827d`); Platform owns `trimesh`/`manifold3d`/WASM mesh-remix runtime; Core enforces zero-`OCP` importability of `design/`, `print_settings.py`, `geometry/glb.py`, and nominal constant modules (`lego/constants.py`, `mechanical/screws/constants.py`).

*(Note: public `build.toml` preset registration is unchanged and remains explicit-approval-only per `vibe/INSTRUCTIONS.md` §6.)*

---

## Sign-Off

### Pre-Implementation Gates
- [x] **Pre-code Independent Reviewer** *(Pass 6 on revised brief: `APPROVE WITH COMMENTS`, 0 blocking)* — verdict appended below
- [x] **Human Design Gate** *(approved 2026-12-19 contingent on passing Pass 6 pre-code review)*

### Implementation & Verification
- [x] All Implementation Plan tasks (`T1`–`T7`) completed (`[x]`)
- [x] Validation & tests passed — summary: `flake8 .`, `check_license_headers.py` (155 files), `check_no_main_blocks.py`, `check_dead_code.py` (158 files), `check_mcp_import_isolation.py`, `check_backend_isolation.py` (Layer A + strict zero-OCP + Layer B), `check_doc_links.py` (50 files), `gen_engine_api.py --check`, `validate_engine_api.py` (`1.3`, 95 classes), `check_visual_contract_freshness.py --backend cadquery` (45/45 fresh), and `python3 -m pytest tests/ -q` (1141 passed, 9 skipped, 9 xfailed).

### Post-Implementation / PR Review
- [ ] **Independent Reviewer** (fresh-context PR diff review via `vibe/agents/reviewer.md`) — verdict: <!-- APPROVE | APPROVE WITH COMMENTS -->
- [ ] **Merged** — <!-- Autonomous squash-merge per vibe/references/git-and-pr-policy.md -->

---

## Independent Review Log
<!-- Appended by pre-code fresh-context reviewer subagent(s) with verdict, findings, and verified checks (post-implementation PR reviews are posted on the PR, not appended here). -->

### Pre-Code Independent Reviews (Passes 1–4, Prior Draft Incl. `vibe_cading/mesh/`) — 2026-12-18

- **Pass 1 (`BLOCK`):** Caught `pip install "vibe_cading[mesh]"` pulling `cadquery`, missing `validate_engine_api.py` exclusion, AGPLv3 header gate conflict, `SpurGear`/`CableClip` signature & CI gating gaps, and missing `AssetResolver` `allowed_roots`.
- **Pass 2 (`BLOCK`):** Caught `CableClip` `--allow-legacy` & `--describe` fixture gap, `print_settings.py` `strict` flag gap, `Mesh.from_solid()` seam welding, and `BRep_Tool` vs. `ShapeAnalysis_Shell`.
- **Pass 3 (`BLOCK`):** Caught `ShapeAnalysis_Shell.LoadShells()` false-positive on open/reversed shells (replaced with live-verified per-shell `BRep_Tool.IsClosed_s` + `CheckOrientedShells(sh, True, True)` + loose-face check) and `--no-user-profiles` import-time `load_env_file()` bypass.
- **Pass 4 (`APPROVE WITH COMMENTS`, 0 blocking):** Verified all blocking findings resolved on live source and 14 live OCP 7.9 shapes; logged 4 non-blocking implementation notes (preserving 0-arg `_resolve_user_file` monkeypatches at `tests/test_tolerance_profile.py` & `tests/tools/test_calibrate.py`, raw `BRep_Builder.Add()` reversed-face control, `pack_glb_bytes()` pre-resolved RGB + `cad_bbox` typing, `profile_sha256` null sentinel, `int`→`float` coercion), all folded into the 2026-12-19 revision above alongside Platform's locked contract and scope split.

### Pass 5 (Pre-Code Independent Review — Updated Locked-Contract Brief) — 2026-12-19

#### Verdict
`BLOCK`

#### Blocking Findings

1. **Zero-`OCP` CI enforcement cannot fail on PEP 562 lazy `vibe_cading/design/` or function-local `OCP` imports** (`docs/design_plans/2026-12-18-platform-design-contract_design.md:146,272,276,291,299`; live `vibe_cading/tools/check_backend_isolation.py:30-31,64-88,242`)
   - **What is wrong:** T1 specifies `vibe_cading/design/__init__.py` as PEP 562 lazy, while Layer 3 / T5 / Test 6 add only `"vibe_cading.design"` (not its leaf submodules) to `LAYER_B_MODULES`. Live `check_backend_isolation.py:242` runs `__import__("vibe_cading.design")`, which never executes `schema.py`, `assets.py`, or `protocol.py` on a lazy package (contrast `LAYER_B_MODULES` lines 71–72 listing `mechanical.screws.constants` and `mechanical.screws.protocol` explicitly). Meanwhile, Layer A (`_FORBIDDEN_BACKENDS = ("cadquery", "build123d")`) does **not** check `"OCP"`, and the brief's proposed twin static AST guard rejects only `trimesh`/`manifold3d` — still not `"OCP"`.
   - **Empirical evidence:** A top-level `import OCP` inside `vibe_cading/design/schema.py`, `assets.py`, or `protocol.py` — or a function-local `from OCP...` inside any supposedly zero-`OCP` module (`design/`, `geometry/glb.py`, `print_settings.py`, `lego/constants.py`, `mechanical/screws/constants.py`) — would pass both Layer A and Layer B CI green while breaking Platform's zero-`OCP` FastAPI host and mesh worker. Violates *A Check That Cannot Fail Is Not A Check* (`vibe/INSTRUCTIONS.md` §4) on Success Criterion 3.
   - **Required fix:** (a) Add `"vibe_cading.design.schema"`, `"vibe_cading.design.assets"`, and `"vibe_cading.design.protocol"` to `LAYER_B_MODULES` alongside `"vibe_cading.design"`; (b) extend the twin static AST guard in `check_backend_isolation.py` to reject `"OCP"` (in addition to `"trimesh"` / `"manifold3d"`) across all strictly zero-`OCP` modules (`vibe_cading/design/`, `vibe_cading/geometry/glb.py`, `vibe_cading/print_settings.py`, `vibe_cading/lego/constants.py`, `vibe_cading/mechanical/screws/constants.py`); and (c) include a planted-`OCP` negative-control test in `tests/test_backend_isolation.py`.

2. **Empirical `profile` / `profile_sha256` reconciliation breaks for legacy internal readers and multi-profile models** (`docs/design_plans/2026-12-18-platform-design-contract_design.md:98,115,136-137,290`; live `parts/arrma_vorteks_223s/motor_mount_plate.py:19-34,102-108`)
   - **What is wrong:** `track_profile_reads()` is specified as observe-only, with no active default-profile context override and no rule reconciling requested `--profile` vs. observed reads in `manifest.json` / `profile_sha256`. On a legacy class lacking a `profile` constructor parameter that calls `get_profile()` internally (explicitly required by Test 5), `--profile petg` or `--profile @/path/profile.json` cannot be injected into `__init__`, so `get_profile()` silently falls back to `fdm_standard` — leaving `manifest.profile` and `profile_sha256` either lying (if filled from the requested flag) or unspecified. Furthermore, real in-repo `MotorMountPlate` (`parts/arrma_vorteks_223s/motor_mount_plate.py:33,102-108`) has no `profile` kwarg and reads **two** distinct `ToleranceProfile`s during build (`resolve_profile(self.material)` and a zero-clearance `ToleranceProfile("legacy", ...)`), which cannot be safely collapsed to one profile hash without a defined rule.
   - **Empirical evidence:** Confirmed directly in `vibe_cading/print_settings.py:655-710` (`get_profile()` reads only `PRINT_PROFILE` when `name is None`, which cannot represent an in-memory `@profile.json` snapshot; `resolve_profile()` delegates `str | None` to `get_profile()`, which would also double-record if both hooks append unconditionally) and live `parts/arrma_vorteks_223s/motor_mount_plate.py:25,33,102-108`.
   - **Required fix:** (a) Specify an optional `ContextVar`-backed default-profile override (e.g., `track_profile_reads(default_profile=...)` or a companion context manager in `print_settings.py`, with `resolve_profile()` recording only when `isinstance(profile, ToleranceProfile)` to avoid double-recording) so `get_profile(None)` inside legacy classes honors `--profile <name>` and `--profile @/path/profile.json`; (b) specify the exact deterministic rule mapping `(passed_to_ctor, observed_reads)` to `manifest["profile"]` and `cache_key_inputs["profile_sha256"]` (when `not applied`: `profile.grades = null`, `profile_sha256 = null`; when `applied`: record the observed profile(s) rather than unapplied CLI intent, and when >1 distinct profiles are observed, hash the canonical ordered list of distinct grade dicts so cache keys cannot silently drop a second profile dependency).

3. **Underspecified shared-contract interfaces (`DesignProtocol` / asset injection and `engine_api.json` v1.3 `"design"` schema + test coverage)** (`docs/design_plans/2026-12-18-platform-design-contract_design.md:36,74-85,117,137,178-267,272,277,291`; live `tests/tools/test_engine_api_allowed_values.py:62-75,706-726,763-784`)
   - **What is wrong (a — `DesignProtocol` & asset passing):** `DesignProtocol` is a named deliverable (`vibe_cading/design/protocol.py`, T1) and `design_build.py` accepts `--assets` / `--assets-root`, yet `## Data & Interface Contracts` never defines `DesignProtocol`'s members, how `design_build.py` passes resolved assets (`assets: Mapping[str, Path]` vs. `AssetResolver`, constructor kwarg vs. opt-in signature check) to a `DESIGN`-bearing B-rep class with non-empty `DesignMeta.assets`, what error triggers when `meta.assets` is non-empty without `--assets` / `--assets-root`, or the exact canonical input to `cache_key_inputs.assets_sha256` (empty `()` vs. non-empty).
   - **What is wrong (b — `engine_api.json` v1.3 `"design"` wire contract & missing positive-control test):** Lines 84 & 277 bump `SCHEMA_VERSION` to `"1.3"` and add an always-present `"design"` key on every class record, but never specify the wire JSON shape of a non-null `"design"` entry (e.g., `DesignSpec.to_dict()` vs. `to_json_schema()`) or what `validate_engine_api.py` enforces on it. Because all 95 existing classes in `vibe_cading/engine_api.json` lack `DESIGN` (emitting `"design": null`), omitting a synthetic AST positive-control test (covering both `ast.Assign` and typed `ast.AnnAssign` like `DESIGN: ClassVar[DesignSpec] = DesignSpec(...)`) plus validator rejection tests leaves the v1.3 extraction/validation path untested on live artifacts. Additionally, live `tests/tools/test_engine_api_allowed_values.py:70-74` (`records` fixture) hardcodes `exclude = [mcp, geometry]` (will leak `vibe_cading.design.*` unless updated alongside `gen_engine_api.py`), and `base_rec` at lines `768-776` (and line `706`) omits `"design": None` and will fail once `validate_engine_api.py` requires the always-present `"design"` key.
   - **Required fix:** (a) Add `DesignProtocol` and the `design_build.py` asset-injection + `assets_sha256` contract (empty vs. non-empty `meta.assets` and missing `--assets`/`--assets-root` error codes) to `## Data & Interface Contracts`; (b) specify the exact `engine_api.json` v1.3 `"design"` wire shape and `validate_engine_api.py` checks, explicitly handle both `ast.Assign` and `ast.AnnAssign` in `extractor.py`, add a synthetic positive-control extraction + negative validator test to Tests row 6, and note the required `tests/tools/test_engine_api_allowed_values.py:70-74,706-711,768-776` fixture updates in T6.

#### Non-Blocking Notes

1. **`ParamSpec` & `validate_params()` edge cases:** Explicitly specify that `validate_params(raw)` rejects unknown keys with `ParamValidationError(..., field=key)` and `to_json_schema()` emits `"additionalProperties": False`; reject non-`None` `choices` on non-`enum` types; guard Python's `bool == int` collision (`True in (1, 2)` is `True`) in `enum` membership and `min`/`max`/`step` checks; clarify line 56 (`"x-choice-labels" / "value_doc"`) so `to_json_schema()` emits `"x-choice-labels"` consistently. *(Predicted cost if deferred: 1–2 small follow-up bugfix PRs once Platform UI exercises invalid/enum inputs.)*
2. **`load_profile_file()` strict schema parsing:** Do not delegate directly to `_profile_from_nested()` / `_fitgrade_from_dict()` (`vibe_cading/print_settings.py:315-352`), which silently substitutes defaults on missing keys, coerces `bool` (`float(True) == 1.0`), and accepts `NaN`/`Inf`. Require `free`/`slip`/`press` dicts with finite non-`bool` `radial` & `axial` (optional `slot` defaulting to `0.0`, matching `vibe_cading/print_profiles.json:7-16` where `resin_precise`/`cnc` omit `slot`), reject multi-key dicts (`len != 1`), specify the `design_build.py` error code (`UNKNOWN_PROFILE`), and avoid calling the unwrapped single-profile object "flat" (since `print_settings.py` already uses "flat" for legacy `z_clearance`/`free_fit` entries). *(Predicted cost if deferred: low, ~15 min PR-review fix, or silent malformed-snapshot fallback if missed.)*
3. **`AssetResolver` multi-root & missing-vs-path error semantics:** When resolving relative paths against multiple `--assets-root` entries, check containment against the same joined root (`real_candidate.is_relative_to(real_root)`) and check existence across roots before failing; reject blank/whitespace paths (`os.path.realpath("")` resolves to `cwd`) and `file:` URIs; raise `MissingAssetError` (`MISSING_ASSET`) for a contained-but-nonexistent file and `AssetPathError` (`ASSET_PATH_ERROR`) for directories, escapes, or URLs. *(Predicted cost if deferred: low, ~15 min edge-case test fix.)*
4. **`design_build.py` operational & legacy-mode details:** Clarify whether `is_watertight == False` fails a build with `NON_WATERTIGHT_OUTPUT` (`status: "error"`) or succeeds with `geometry.is_watertight: false` (since `NON_WATERTIGHT_OUTPUT` is in the error-code list at line 266); restore mutated `os.environ` keys in `try/finally` inside `design_build.main()` and run the `--no-user-profiles` isolation test in a fresh subprocess so import-time `load_env_file()` is genuinely tested without leaking env state across `pytest -n auto` tests; exclude `profile` (and `assets`) from `params_canonical_sha256` on `--allow-legacy` classes, pass `allow_nan=False` to canonical `json.dumps`, specify legacy `manifest["design"]` fallback values, and consider making `cad_bbox` optional (`None` = compute from kept vertices) in `pack_glb_bytes()` for Platform's mesh worker. *(Predicted cost if deferred: low–medium — in-process env pollution can cause flaky xdist test ordering; watertight error ambiguity could require a follow-up Platform sync.)*
5. **Reference-doc freshness (`docs/print-tolerances.md`):** Per `vibe/INSTRUCTIONS.md` §"Reference-Doc Freshness", modifying `print_settings.py` and adding `vibe_cading/tools/design_build.py` triggers refreshing citing docs; `docs/print-tolerances.md:3,297` links `../vibe_cading/print_settings.py#L689` (already at L699 and will shift further after T3). *(Predicted cost if deferred: very low — doc anchor drift only.)*

#### Verified Checks
- Verified worktree HEAD `47e827d` (`feat/platform-design-contract`) and `git log -n 5` (PR #117 Apache-2.0, PR #118 `local/` config + `0.7.0`).
- Read primary sources directly: `pyproject.toml`, `vibe_cading/__init__.py`, `vibe_cading/print_settings.py`, `vibe_cading/_user_config.py`, `vibe_cading/_env.py`, `vibe_cading/print_profiles.json`, `vibe_cading/lego/__init__.py`, `vibe_cading/lego/constants.py`, `vibe_cading/mechanical/screws/constants.py`, `vibe_cading/mechanical/gears/{spur,bore}.py`, `vibe_cading/mechanical/enclosures/cable_clip.py`, `parts/arrma_vorteks_223s/motor_mount_plate.py`, `vibe_cading/protocols.py`, `vibe_cading/geometry/{__init__,bbox,io,solid,svg}.py`, `vibe_cading/tools/{render_3d,model_loader,check_backend_isolation,check_license_headers,check_no_main_blocks,check_dead_code,check_mcp_import_isolation,check_doc_links,check_visual_contract_freshness,gen_engine_api,validate_engine_api}.py`, `vibe_cading/tools/engine_api/extractor.py`, `.github/workflows/{ci,engine-api}.yml`, `requirements-ci-build123d.txt`, `pytest.ini`, `.flake8`, `docs/releasing.md`, `CHANGELOG.md`, `tests/conftest.py`, `tests/test_tolerance_profile.py:515-600`, `tests/tools/test_calibrate.py:380-430`, `tests/test_backend_isolation.py`, `tests/tools/test_render_3d.py`, `tests/tools/test_engine_api_allowed_values.py`, `vibe/skills/{parametric-design-ux,mesh-remix}/SKILL.md`, and both archived inbox files under `/workspaces/vibe-cading/state/agy/done/`.
- Confirmed line citations and live baseline checks:
  - `python3 vibe_cading/tools/check_backend_isolation.py` → `Layer A OK`, `Layer B OK`; verified `vibe_cading.{geometry,print_settings,lego.constants,mechanical.screws.constants}` import with zero non-stdlib (`OCP`/`cadquery`/`build123d`/`numpy`/`vtk`) modules.
  - `python3 vibe_cading/tools/check_license_headers.py` → `All 149 Python files have the Apache-2.0 SPDX license header.`
  - `python3 vibe_cading/tools/check_no_main_blocks.py`, `check_dead_code.py`, `check_mcp_import_isolation.py`, `gen_engine_api.py --check`, `validate_engine_api.py` → all exit `0` (`schema_version=1.2`, `95` classes).
  - `python3 vibe_cading/tools/check_doc_links.py docs/design_plans/2026-12-18-platform-design-contract_design.md` → `OK: no broken relative links in 1 scanned Markdown file(s).`
  - Isolated `tmp/probe_watertight.py` (deleted after run) verified the brief's per-shell `BRep_Tool.IsClosed_s` + `ShapeAnalysis_Shell.CheckOrientedShells(sh, True, True)` + `HasFreeEdges()` + `HasBadEdges()` + loose-face formula on 15 live OCP shapes (box, cylinder, sphere, torus, 2-shell hollow box, sewn 6-face shell, STEP round-trip, `SpurGear`, `LegoTechnicBeam` → `True`; sewn 5-face open shell, raw unsewn 1-reversed-face shell, box + loose face compound → `False`; single loose face, `Solid.empty()` → `None`).

### Pass 6 (Pre-Code Independent Review — Post-Pass-5 Revised Brief) — 2026-12-19

#### Verdict
`APPROVE WITH COMMENTS`

#### Blocking Findings
None. All three Pass 5 blocking findings and all five Pass 5 non-blocking notes are resolved cleanly against live worktree source (`47e827d`) and the locked Core ↔ Platform contract (`state/agy/done/20261219T055634...` & `20261219T070510...`).

#### Non-Blocking Notes
1. **Gate 0-shell non-empty outputs (`is_watertight is None`) in `design_build.py` (line 133 vs. line 136):** Live OCP probe confirmed that a single loose 2D face (`BRepBuilderAPI_MakeFace`) has `solid.is_empty == False`, `solid.solid_count == 0`, tessellates cleanly (`2` triangles), and returns `is_watertight == None` from the per-shell helper. After checking `solid.is_empty` → `GEOMETRY_ERROR`, gate `design_build.py` on `is_watertight is not True` (rather than strictly `is_watertight is False`) so 0-shell 2D face/wire outputs also fail with `NON_WATERTIGHT_OUTPUT` instead of shipping with `status: "ok"`. *(Predicted cost if deferred: low — 1-line guard fix, or rare 2D-face generator slipping past the watertightness gate.)*
2. **Keep `track_profile_reads()` class-free in `vibe_cading/print_settings.py` (T3):** `gen_engine_api.py` catalogs public classes from `vibe_cading/print_settings.py` (`FitGrade`, `ToleranceProfile`). Implement `track_profile_reads()` via `@contextlib.contextmanager` yielding a `list[ToleranceProfile]` (or an underscored helper `_ProfileReadTracker`), never a public class, so `engine_api.json` stays at 95 classes (Success Criterion 4). *(Predicted cost if deferred: trivial — caught immediately by `gen_engine_api.py --check` / `test_engine_api_allowed_values.py`.)*
3. **Lock AST-extracted `"design"` parity to `DesignSpec.to_dict()` & include `test_schema_version_is_1_2` (T6):** Because `extractor.py` runs pure-stdlib AST without importing `vibe_cading.design`, it must materialize omitted dataclass defaults (`visibility`, `coordinate_frame`, `default_view`, `assets`, `callout_anchors`, `presets`, `ParamSpec` optional fields) and serialize `PresetSpec.values` / `ParamSpec.choice_labels` pair tuples to dicts identically to `DesignSpec.to_dict()`. Assert `extracted.design == SyntheticClass.DESIGN.to_dict()` in the T6 synthetic positive-control test, and update `tests/tools/test_engine_api_allowed_values.py:697-699` (`test_schema_version_is_1_2`) alongside the cited lines `706-726`. *(Predicted cost if deferred: low — caught in T6 pytest, ~10 min fix.)*
4. **Resolve both OCCT distribution names in `cache_key_inputs["kernel_versions"]` (T4):** Live environment has `cadquery-ocp` (`7.9.3.1.1`) under CadQuery, whereas `requirements-ci-build123d.txt` installs `cadquery-ocp-novtk`. When `"OCP" in sys.modules`, check both `"cadquery-ocp"` and `"cadquery-ocp-novtk"` via `importlib.metadata.version()` so OCCT version provenance is populated under both backends. *(Predicted cost if deferred: low — missing OCCT version key in `test-build123d` manifests.)*
5. **Minor T1/T7 polish (`ParamSpec.max_length` bool guard & full `docs/print-tolerances.md` anchor sweep):** Explicitly reject `isinstance(max_length, bool)` in `ParamSpec` (since `isinstance(True, int)` and `True >= 1`), and during T7 refresh all drifted `print_settings.py#L...` anchors in `docs/print-tolerances.md` (lines `3`, `21`, `41`, `112`, `128`, `139`, `213`, `246`, `273`, `297` — not only `#L689`). *(Predicted cost if deferred: very low — minor edge-case hardening and doc-anchor accuracy.)*

#### Verified Checks
- Confirmed worktree HEAD `47e827d` (`feat/platform-design-contract`) and `git status -s` (no tracked source edits; only untracked design brief).
- Read primary sources directly against every claim and citation in the brief: `vibe/agents/reviewer.md`, `vibe/INSTRUCTIONS.md`, `vibe_cading/__init__.py`, `vibe_cading/_env.py`, `vibe_cading/print_settings.py`, `vibe_cading/print_profiles.json`, `vibe_cading/protocols.py`, `vibe_cading/lego/__init__.py`, `vibe_cading/lego/constants.py`, `vibe_cading/lego/technic_beam.py`, `vibe_cading/mechanical/screws/constants.py`, `vibe_cading/mechanical/holes.py`, `vibe_cading/mechanical/gears/{spur,bore}.py`, `vibe_cading/mechanical/enclosures/cable_clip.py`, `parts/arrma_vorteks_223s/motor_mount_plate.py`, `vibe_cading/geometry/{__init__,bbox,io,solid,svg,_interop}.py`, `vibe_cading/tools/{check_backend_isolation,check_dead_code,check_license_headers,check_mcp_import_isolation,render_3d,model_loader,gen_engine_api,validate_engine_api}.py`, `vibe_cading/tools/engine_api/extractor.py`, `.github/workflows/{ci,engine-api}.yml`, `pyproject.toml`, `hatch_build.py`, `.flake8`, `requirements-ci.txt`, `requirements-ci-build123d.txt`, `CHANGELOG.md`, `docs/{releasing,print-tolerances}.md`, `vibe/skills/{parametric-design-ux,mesh-remix}/SKILL.md`, `tests/{conftest,test_imports,test_backend_isolation,test_tolerance_profile}.py`, `tests/tools/{test_calibrate,test_render_3d,test_engine_api_allowed_values}.py`, and both archived Core ↔ Platform sync records under `/workspaces/vibe-cading/state/agy/done/`.
- Ran baseline repo gates in worktree (all exit `0`): `check_backend_isolation.py` (`Layer A OK`, `Layer B OK`), `check_license_headers.py` (`149` files OK), `check_no_main_blocks.py`, `check_dead_code.py` (`152` files clean), `check_mcp_import_isolation.py`, `gen_engine_api.py --check`, `validate_engine_api.py` (`schema_version=1.2, 95 classes`), and `check_doc_links.py docs/design_plans/2026-12-18-platform-design-contract_design.md`.
- Verified zero-`OCP` importability of `vibe_cading.{geometry,print_settings,lego.constants,mechanical.screws.constants}` (`LEAKED: []`).
- Ran isolated `tmp/probe_pass6.py` (deleted after run) verifying: (a) `@runtime_checkable` `DesignProtocol` `isinstance()` works on both class and instance in Python `3.12.3`; (b) per-shell `ShapeAnalysis_Shell` watertightness formula on `box` (`True`), `LegoTechnicBeam(5)` (`True`), `MotorMountPlate()` (`True`), `SpurGear(2, 20, 6, 4)` (`True`), open 5-face shell (`False`), raw unsewn 1-reversed-face shell with `Closed(True)` & `Closed(False)` (`False`), box + loose face compound (`False`), `Solid.empty()` (`None`), and single loose 2D face (`None`, `is_empty=False`, `solid_count=0`, `2` triangles); and (c) live `importlib.metadata.version()` returns `cadquery=2.8.0`, `cadquery-ocp=7.9.3.1.1`.
- Confirmed `grep` across `vibe_cading/`, `parts/`, `tests/` for `_load_json_profiles`, `_resolve_user_file`, `load_env_file`, `engine_api`, and `SCHEMA_VERSION` matches every compatibility assumption in the brief.
