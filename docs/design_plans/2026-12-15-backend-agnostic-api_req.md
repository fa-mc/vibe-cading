# Requirements: Backend-Agnostic CAD API, Protocols, and `build123d` Interop
<!-- Filename: 2026-12-15-backend-agnostic-api_req.md  (tracked in git under docs/design_plans/) -->

## Meta
- **Initiator role**: `@admin` (orchestrator), per human maintainer direction
- **Date**: `2026-12-15`
- **Domain integrity gate**: **YES** — modifies core geometry/protocol data contracts (`PartProtocol`, `CutterProtocol`, `ScrewProtocol`, `NutProtocol`, `JointProtocol`, `HubInterface`, `WheelFace`, `Gear`, `FastenerDrive`), introduces the canonical `vibe_cading.geometry.Solid` boundary type, centralizes `ToleranceProfile` resolution, updates `engine_api.json` schema metadata, and replaces CadQuery's SVG exporter with a canonical pure-OCP HLR SVG renderer pinned against all 42 registered `visual_contracts.toml` contracts (43 tracked `.svg` files).

---

## Problem Statement
`vibe-cading` is conceptually backend-agnostic at its parameter, tolerance, and metadata layers (`engine_api.json`, `print_settings.py`, `lego/constants.py`, `Bore.profile_2d()`, `WheelSpec`), yet mechanically locked to `cadquery.Workplane` at every public protocol, model return value, CLI tool, build pipeline entry point, and MCP compile handler. Every protocol (`CutterProtocol`, `ScrewProtocol`, `NutProtocol`, `JointProtocol`, `HubInterface`, `WheelFace`, `Gear`, `FastenerDrive`) hardcodes `cq.Workplane`, callers program directly against CadQuery's stateful stack API (`.val()`, `.solids().vals()`, `.val().BoundingBox()`, `.translate()`, `.cut()`), and `WheelFace.build_web_solid()` accepts a raw `cq.Workplane` input. In addition, several pre-existing contract inconsistencies (`Shaft.to_cutter()` missing `profile`, `DiscMagnet`/`BarMagnet` using `.pocket()`, `ClearanceHole`/`CounterboreHole` hardcoding `"fdm_standard"`, duplicated profile resolvers, and `engine_api.json` marking pure-cutter and pure-data classes with `"result_accessor": ".solid"`) weaken the public contract. Switching a model or the whole library to another CAD backend such as `build123d` today would break every protocol, every tool, and every visual contract.

## User Story / Motivation
As a maintainer and OSS contributor of `vibe-cading`, I need a backend-neutral public API and protocol surface — validated end-to-end with a real `build123d` pilot part — so that we can migrate models from CadQuery to `build123d` (or adopt another CAD backend) incrementally without breaking public protocols, downstream callers, tooling, MCP compilation, or byte-pinned visual contracts.

---

## Decisions Already Locked (Human Maintainer, 2026-12-15)
Confirmed interactively by the human maintainer before drafting:
- **D1 — Scope (Full Phases 1–3):** Cover the complete architecture and phased plan across:
  - Phase 1: Backend-neutral `vibe_cading.geometry` boundary layer (`Solid`, `BBox`, canonical OCP HLR SVG/STEP/STL I/O), unified protocols + centralized `resolve_profile`, and tool/build/MCP consolidation.
  - Phase 2: Protocol drift fixes, `engine_api.json` capability metadata, and clean pre-1.0 cutover of model `.solid` / `.to_cutter()` / `.male()` / `demo()` / `assemble()` return types to `Solid`.
  - Phase 3: `build123d` pilot part + packaging/CI/Dockerfile support proving end-to-end execution without CadQuery lock-in.
- **D2 — Compatibility Scope (OCCT-first public neutrality):** The *public* API (`Solid`, protocols, tools, MCP) MUST hide both `cq.Workplane` and `OCP.TopoDS.TopoDS_Shape` so non-OCCT backends remain architecturally viable at the component boundary, while the *internal* interop bridge and B-Rep analysis tools (`face_catalog`, `hole_finder`, `face_distances`, `section_slicer`, `boolean_diff`, `SolidProbe`) standardize on `OCP.TopoDS_Shape` for zero-copy CadQuery ↔ `build123d` interop.
- **D3 — Return-Type Transition (Clean pre-1.0 cutover):** Package is pre-1.0 (`0.4.x` Alpha → `0.5.0`). `.solid`, `.to_cutter()`, and `.male()` MUST return `Solid` directly with explicit escape hatches (`.to_cadquery()`, `.to_build123d()`, `.to_ocp()`, `Solid.from_native()`). `Solid` MUST NOT carry CadQuery `Workplane` compatibility proxy shims (`.val()`, `.solids().vals()`, etc.) that perpetuate CadQuery lock-in.
- **D4 — Visual Contracts SVG Stability:** `vibe_cading.geometry` MUST provide a canonical pure-OCP HLR SVG renderer so that migrating a model between CadQuery and `build123d` preserves byte-identical `visual_contracts/*.svg` files whenever 3D B-Rep geometry is unchanged.

---

## Functional Requirements
1. **R1 — Backend-neutral `vibe_cading.geometry` boundary layer.**
   The package MUST introduce `vibe_cading.geometry` exposing an immutable `Solid` value object and frozen `BBox` dataclass. `Solid` MUST support only boundary-level operations (rigid transforms: `translate`, `rotate`, `mirror`; CSG booleans: `union`, `cut`, `intersect`; inspection: `bounding_box()`, `volume`, `solid_count`, `solids()`, `tessellate(tolerance)`; I/O: `export_step`, `export_stl`, `export_svg`, plus module-level `import_step`; and explicit native interop: `Solid.from_native(obj)`, `.to_cadquery()`, `.to_build123d()`, `.to_ocp()`). `vibe_cading.geometry` MUST NOT become a CAD modeling DSL (no sketching, workplanes, fillets, chamfers, lofts, or topological edge selectors) and MUST NOT import `cadquery` or `build123d` at module load.
2. **R2 — Canonical pure-OCP HLR SVG renderer.**
   `vibe_cading.geometry` MUST implement SVG projection directly on `OCP` (`HLRBRep_Algo`, `HLRBRep_HLRToShape`, `BRepLib.BuildCurves3d_s`, `TopTools_IndexedMapOfShape`, `GCPnts_QuasiUniformDeflection`, `BRepBndLib.AddOptimal_s`) with zero `cadquery` import, producing output that passes `vibe_cading/tools/check_visual_contract_freshness.py` with **zero byte drift** across all 42 registered `visual_contracts.toml` contracts (43 tracked `.svg` files, 1 coverage-exempt assembly SVG).
3. **R3 — Unified, backend-neutral protocol hierarchy.**
   All public protocols MUST live in a coherent, discoverable hierarchy (including a new `PartProtocol` for `.solid -> Solid`), with zero `cadquery` imports and `Solid` as the sole geometry return/argument type:
   - `PartProtocol` (`.solid -> Solid`), `CutterProtocol` (`.to_cutter(profile=None) -> Solid`)
   - `ScrewProtocol`, `NutProtocol`, `JointProtocol` (composed explicitly from `PartProtocol` / `CutterProtocol` where applicable)
   - `FastenerDrive` aligned with the protocol convention (convert to `Protocol` or document explicit ABC rationale with `Solid` return type)
   - `HubInterface` and `WheelFace` decoupled from `cq.Workplane`
   - `profile` typed as `ProfileSpec = ToleranceProfile | str | None` via `if TYPE_CHECKING:` (replacing `"object | None"`).
4. **R4 — Centralized `ToleranceProfile` resolution & consistent defaults.**
   `vibe_cading/print_settings.py` MUST export `ProfileSpec = ToleranceProfile | str | None` and `resolve_profile(profile: ProfileSpec = None) -> ToleranceProfile`, accepting `None`, a profile name `str`, or an existing `ToleranceProfile`. All duplicated local resolvers (`hub_interfaces.resolve_profile`, `holes._resolve_profile`, inline branches in `nuts/metric.py`, `bearings.py`, `magnets.py`, `screws/*.py`) MUST delegate to it. `ClearanceHole.__init__` and `CounterboreHole.__init__` MUST default `profile: ProfileSpec = None` (honoring `.env` `PRINT_PROFILE`) rather than hardcoding `"fdm_standard"`.
5. **R5 — Close protocol drift & eliminate cross-boundary native geometry injection.**
   - `Shaft.to_cutter()` (`vibe_cading/lego_adapters/servos/shaft.py`) MUST conform to `CutterProtocol` (accept `profile: ProfileSpec = None`).
   - `DiscMagnet` and `BarMagnet` (`vibe_cading/mechanical/magnets.py`) MUST implement `CutterProtocol` (`.to_cutter(profile=None) -> Solid`), with explicit disposition of `.pocket()` (remove pre-1.0 or keep thin alias).
   - `Bearing` (`outer_pocket`, `shaft_cutter`) MUST return `Solid`, accept `ProfileSpec`, and be explicitly documented as a multi-cutter component outside single-cutter `CutterProtocol`.
   - `MetricHexNut` / `NutProtocol` `fit` asymmetry MUST be resolved explicitly in the protocol contract.
   - `WheelFace.build_web_solid()` MUST NOT accept a `cq.Workplane` argument (`rear_gusset` decoupled so `WheelRim` fuses gusset itself, or typed strictly as `Solid | None`).
   - `HubInterface` pure-math dimensional spec MUST be cleanly separable from geometry builders (returning `Solid` or pure 2D profiles), and `Gear`'s pure-math primitives (`involute_tooth_profile_2d`, `gear_blank_with_teeth_2d`, `center_distance_to`) MUST remain backend-free while `bore_cutter` / `mesh_with` / `.solid` return `Solid`.
6. **R6 — Clean pre-1.0 cutover of model outputs to `Solid`.**
   All concrete model classes across `vibe_cading/`, `parts/`, and `experiments/` (~80 `.solid` classes, 30 `.to_cutter()` classes, 2 `.male()` classes, 29 `demo()` classmethods, and 2 `assemble()` modules) MUST return `Solid` (and `list[tuple[Solid, str, str]]` or typed assembly items for `demo()`/`assemble()`). Model `_build()` internals MUST remain idiomatic native CadQuery (for existing parts) or native `build123d` (for new/migrated parts), wrapping with `Solid.from_native(...)` at the boundary.
7. **R7 — Pipeline, CLI tools, viewer, and MCP consolidation onto `vibe_cading.geometry`.**
   `build.py`, `vibe_cading/mcp/tools.py`, and all geometry-consuming tools under `vibe_cading/tools/` (`model_loader.py`, `preview.py`, `view.py`, `check_topology.py`, `boolean_diff.py`, `surface_diff.py`, `step_primitives.py`, `step_preview.py`, `step_summary.py`, `face_catalog.py`, `face_distances.py`, `hole_finder.py`, `section_slicer.py`, `gen_gallery.py`, plus `render_png.py` and `dfam_check.py` from in-flight tooling) MUST consume `Solid` and route STEP/STL/SVG export, STEP import, bounding-box, topology count, and tessellation through `vibe_cading.geometry` / `OCP` — eliminating direct `cadquery` imports from `build.py`, `mcp/tools.py`, `preview.py`, `step_preview.py`, `check_topology.py`, `surface_diff.py`, `boolean_diff.py`, `step_primitives.py`, and `view.py`. Multi-part `view.py --export` MUST export a multi-body compound rather than boolean-unioning distinct assembly parts.
8. **R8 — Accurate `engine_api.json` capability metadata (minor additive schema bump).**
   `vibe_cading/tools/engine_api/extractor.py` and `validate_engine_api.py` MUST bump `SCHEMA_VERSION` (`1.1 -> 1.2`) additively to record accurate class accessors/capabilities (distinguishing parts exposing `.solid`, pure cutters exposing `.to_cutter()`, joints exposing `.male()` + `.to_cutter()`, and non-geometry data carriers such as `ToleranceProfile`, `FitGrade`, `WheelSpec`) so non-solid classes no longer falsely advertise `"result_accessor": ".solid"`.
9. **R9 — Import-isolation & backend-independence guards (CI-enforced).**
   - Importing `vibe_cading`, `vibe_cading.geometry`, `vibe_cading.protocols`, `vibe_cading.print_settings`, `vibe_cading.tools.model_loader`, or `vibe_cading.mcp.tools` MUST NOT pull `cadquery` or `build123d` into `sys.modules`.
   - Existing MCP import-isolation (`check_mcp_import_isolation.py`) MUST continue to pass unchanged.
   - A new CI guard MUST verify zero `cadquery` imports in protocols, `vibe_cading/geometry/`, `build.py`, `vibe_cading/mcp/`, and the migrated core `vibe_cading/tools/` modules (with an explicit allowlist for any intentionally CQ-specific helper).
10. **R10 — Packaging, CI, and Docker support for optional `build123d` backend.**
    `pyproject.toml` MUST declare explicit backend dependency strategy (accounting for the verified upstream PyPI `cadquery-ocp` vs `cadquery-ocp-novtk` / OCCT 7.9 vs 8.0 split). `.github/workflows/ci.yml` MUST include a **zero-CadQuery `build123d` test job** proving `vibe_cading.geometry`, protocols, core tools, MCP `compile_model`, and the `build123d` pilot part run with `cadquery` completely absent. `docker/Dockerfile` MUST document and support `build123d` cleanly without duct-tape raw pip overrides that break `cadquery`.
11. **R11 — Phase 3 `build123d` pilot part.**
    Ship at least one real parametric model implemented natively in `build123d` that implements `PartProtocol` (and exercises cross-backend `Solid` composition / cutter interop), passing `preview.py` (canonical OCP SVG), `check_topology.py`, `surface_diff.py`, `boolean_diff.py`, `mcp.compile_model`, `test_protocols.py`, and STEP/STL export with zero tool changes. (Do NOT register the pilot in `build.toml` without explicit human confirmation per `vibe/INSTRUCTIONS.md`.)
12. **R12 — Test suite migration & strict protocol contract verification.**
    Update `tests/_geom_probe.py` (`SolidProbe` accepting `Solid`), `tests/test_protocols.py` (asserting `isinstance(..., Solid)`, calling `to_cutter(profile=...)` with both a `ToleranceProfile` and a `str`, and checking signatures via `inspect.signature` so parameter drift like `Shaft.to_cutter` fails CI), and all ~30 affected test files. Add dedicated unit tests for `vibe_cading.geometry.Solid` (transforms, booleans, immutability, bbox, volume, solid count, tessellation, STEP/STL/SVG export, zero-copy OCP `TopoDS_Shape` interop).
13. **R13 — Licensing, reference docs, and `cq_utils` posture.**
    All new `.py` files MUST carry the AGPLv3 license header. User-facing reference docs citing the changed public surface (`README.md`, `docs/print-tolerances.md`, `docs/screws.md`, `docs/mcp.md`, `docs/viewer.md`) MUST be refreshed in the same PR. `vibe_cading/cq_utils.py` MUST be positioned explicitly as CadQuery-backend internal utilities (either kept with explicit backend-scoped docs or re-homed under a CadQuery backend package with clean migration plan).

---

## Non-Functional Constraints
- **Zero visual-contract regression:** All 42 registered contracts in `visual_contracts.toml` (43 tracked `.svg` files total) MUST remain byte-identical under `python3 vibe_cading/tools/check_visual_contract_freshness.py` when rendered via the canonical pure-OCP HLR SVG renderer (no mass visual-contract churn from switching SVG emitters).
- **Zero-copy OCCT interop:** Combining two `Solid` instances backed by `OCP.TopoDS_Shape` (e.g., CadQuery solid + `build123d` cutter, or OCP-imported STEP + model solid) MUST operate directly on `TopoDS_Shape` in memory — never round-tripping through STEP files on disk.
- **No asserted wall-time / CI-step-duration budget** in this requirements set (so no Entry-Point Full-Execution Probe is owed yet). If the TL design adds a concrete runtime budget at any CLI entry point, it MUST be grounded via an end-to-end execution probe per `vibe/INSTRUCTIONS.md` §4 before lock-in.
- **Upstream PyPI packaging constraint (empirically verified 2026-12-15):**
  - `cadquery==2.8.0` requires `cadquery-ocp<8.0,>=7.9.3.1` and imports `OCP.IVtkOCC` / `OCP.IVtkVTK` unconditionally at top level of `cadquery/occ_impl/shapes.py:297-298`.
  - `build123d==0.14.0` (latest) requires `cadquery-ocp-novtk<8.1,>=8.0`.
  - `build123d==0.12.0` requires `cadquery-ocp-novtk<8.0,>=7.9` (OCCT 7.9, same ABI as `cadquery==2.8.0`, but `cadquery-ocp-novtk` shares the `OCP` import namespace without `IVtk*` and clobbers `cadquery-ocp` if naively co-installed via plain `pip`).
  - Therefore, CI and packaging MUST treat `cadquery` and `build123d` as separate optional/selectable backend stacks by default (proving true zero-CadQuery execution in the `build123d` job), while documenting any same-process OCCT-7.9 interop recipe explicitly.
- **Immutability:** `Solid` transforms and booleans MUST return new `Solid` instances and never mutate the receiver's underlying `TopoDS_Shape` (wrapping `BRepBuilderAPI_Transform(..., copy=True)`).

---

## Known Domain Constraints
- **Shared worktree / in-flight branch coordination:** Branch `feat/agent-self-verify-tooling` is currently in progress in `/workspaces/vibe-cading` (bumping `0.4.2 -> 0.4.3`, `TOOL_CONTRACT_VERSION` `1.0 -> 1.1`, adding `vibe_cading/tools/dfam_check.py` and `vibe_cading/tools/render_png.py`, extending `model_loader.py` with `load_target_pieces` / `explode_pieces`, extending `preview.py` with `export_previews_for_solid`, and expanding `mcp/tools.py`). The architecture plan MUST account for those tools, and implementation MUST run on a clean branch rebased onto `main` after `feat/agent-self-verify-tooling` merges (or in an isolated worktree) to avoid merge collisions.
- **All existing CI checks MUST stay green:** `flake8`, `py_compile`, `check_license_headers.py`, `check_no_main_blocks.py`, `check_dead_code.py`, `ocp_vscode` import restriction (only `vibe_cading/tools/view.py`), `check_mcp_import_isolation.py`, `check_doc_links.py`, `pytest`, `build.py --check-topology` (with existing FR3 allowlist), `check_visual_contract_freshness.py`, `check_reference_conformance.py`, and `validate_engine_api.py` / `gen_engine_api.py --check`.
- **`build.toml` registration policy:** Never add a new `[[build]]` entry without explicit user approval.
- **CadQuery SVG byte-identity mechanics (empirically verified against `cadquery==2.8.0`):** Exact match requires `HLRBRep_Algo`, `HLRAlgo_Projector(gp_Ax2(gp_Pnt(), gp_Dir(*projection_dir)))`, `HLRBRep_HLRToShape` visible layers `[VCompound, Rg1LineVCompound, OutLineVCompound]` and hidden layers `[HCompound, OutLineHCompound]`, `BRepLib.BuildCurves3d_s(el, 1e-6)`, edge traversal via `TopTools_IndexedMapOfShape` skipping `BRep_Tool.Degenerated_s`, `GCPnts_QuasiUniformDeflection(curve, 1e-3, first, last)`, and 2D bounds via `BRepBndLib.AddOptimal_s`.
- **Two-level `__init__.py` discipline (`vibe_cading/__init__.py`):** Top-level package must not eagerly re-export model subpackages or pull in CAD kernels.
- **Instruction-graph changes (`vibe/INSTRUCTIONS.md`, `vibe/agents/tl.md`):** Updating agent rules to reflect `Solid` instead of `cq.Workplane` is governed by the *Instruction-Graph Changes* policy (`@admin` + fresh-context review) and is tracked as a follow-up after the code PR lands.

---

## Out of Scope
- Rewriting the ~80 existing CadQuery model `_build()` internals into `build123d` (only their boundary return values switch to `Solid`; only the Phase 3 pilot part is authored natively in `build123d`).
- Building a universal backend-agnostic CAD modeling DSL (sketches, extrudes, fillets, chamfers, lofts, topological edge selectors stay native inside each model's `_build()`).
- Supporting non-OCCT kernels (`manifold3d`, OpenSCAD, mesh-only kernels) in Phase 1–3 implementation (only keeping the *public* `Solid` API free of `OCP` leakage so a future non-OCCT backend implementation remains possible without changing public protocols).
- Adding a `[[build]]` entry in `build.toml` for the `build123d` pilot part (requires explicit human confirmation).
- PyPI publishing of `0.5.0` (release mechanics follow `docs/releasing.md` separately).
- Rewriting `vibe/INSTRUCTIONS.md` / `vibe/agents/*.md` in the same PR (handled in a separate Admin instruction-graph PR once the API lands).

---

## Open Questions
Resolved by the TL in the architecture design brief (`2026-12-15-backend-agnostic-api_design.md`) before Step 4 sign-off:
- [ ] **OQ1 — Exact `Solid` API & internal representation:** Exact method signatures (e.g., `rotate` axis convention, `solids()` returning `tuple[Solid, ...]`, operator overloads `|`/`-`/`&` vs named methods only, `Compound` vs `Solid` handling for multi-body parts like `PrintInPlaceHinge` / `RcWheel` / `ServoMountAssembly`, and `Solid.compound(items)` for multi-body STEP export).
- [ ] **OQ2 — Module placement for protocols & geometry:** Top-level `vibe_cading/protocols.py` + re-exports from `vibe_cading/mechanical/protocols.py` vs keeping `vibe_cading/mechanical/protocols.py`; exact `vibe_cading/geometry/` package layout (`solid.py`, `svg.py`, `io.py`, `backends.py`).
- [ ] **OQ3 — Resolution of specific protocol drifts:**
  - `NutProtocol` + `MetricHexNut` (`fit="captive" | "press"`): standardize `fit` across `NutProtocol` or keep as `MetricHexNut`-specific optional kwarg?
  - `DiscMagnet` / `BarMagnet` `.pocket()`: remove in `0.5.0` cutover or keep thin deprecated alias delegating to `.to_cutter()`?
  - `FastenerDrive`: convert ABC → `Protocol` or keep ABC?
  - `WheelFace.build_web_solid`: move `rear_gusset` union up into `WheelRim._build()` (removing the cross-boundary geometry input completely) vs typing `rear_gusset: Solid | None`?
  - `HubInterface`: split into `HubInterfaceSpec` (pure math) + `HubInterface` (extends spec with geometry methods returning `Solid`), or keep single protocol returning `Solid`?
- [ ] **OQ4 — Eager vs lazy `.solid` policy:** Standardize lazy build across all 53 eager classes in Phase 2, or establish lazy-build as the convention for new/refactored classes while leaving existing `__init__` validation untouched where constructor-time geometry assertions act as input validation?
- [ ] **OQ5 — `demo()` / `assemble()` return contract:** Keep `list[tuple[Solid, str, str]]` or introduce a frozen dataclass `AssemblyItem(solid: Solid, name: str, color: str)` (and how `view.py` + `ocp_vscode.show` render `Solid` / multi-body compounds).
- [ ] **OQ6 — `engine_api.json` 1.2 schema shape:** Exact field name and semantics (`capabilities: list[str]` and/or `result_accessor: str | None`) so `1.1` consumers stay compatible while fixing false `".solid"` records for `HexDrive` and `ToleranceProfile`.
- [ ] **OQ7 — `pyproject.toml`, CI, and Docker `build123d` strategy:** Exact `dependencies` vs `[project.optional-dependencies]` layout (keep `cadquery` in default `dependencies` for `0.5.0` or make `cadquery` + `build123d` symmetric extras?), exact `build123d` version pin for CI (e.g. `0.12.0` vs `0.14.0`), how `docker/Dockerfile` exposes `build123d` without breaking `cadquery`, and exact choice of Phase 3 `build123d` pilot part (new part vs ported leaf primitive + how cross-backend `Solid` interop is tested in both CI jobs).
- [ ] **OQ8 — Phased PR/commit breakdown:** Single PR vs stacked/sequential PRs (Phase 1 → Phase 2 → Phase 3) to keep diffs reviewable and CI gates fast.

---

## Human Confirmation Checkpoint
- [x] Requirements reviewed and confirmed by human — core architectural decisions **D1–D4** explicitly confirmed by the human maintainer in interactive Q&A on `2026-12-15` (Scope: Full Phases 1–3 incl. `build123d` pilot; Compatibility: OCCT-first public neutrality; Cutover: Clean pre-1.0 `Solid` return type with explicit escape hatches; SVG: Canonical pure-OCP HLR renderer).
<!-- Proceeding to Phase 2b (TL architecture design brief) + Step 3.5 (fresh-context independent TL, Developer, and Designer reviews), then pausing at the Step 4 human design approval gate before any production code edits. -->
