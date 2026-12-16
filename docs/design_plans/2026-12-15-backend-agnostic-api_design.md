# Design: Backend-Agnostic CAD API, Protocols, and `build123d` Interop
<!-- Filename: 2026-12-15-backend-agnostic-api_design.md  (tracked in git under docs/design_plans/) -->

## Meta
- **Requirements ref**: [2026-12-15-backend-agnostic-api_req.md](2026-12-15-backend-agnostic-api_req.md)
- **Requester role**: `@admin` (orchestrator), per human maintainer direction (locked decisions D1–D4)
- **Date**: `2026-12-15`
- **Dialog rounds**: 3 (Round 1: D1–D4 locked upfront, OQ1–OQ8 resolved; Round 2: Round 1 review blocks cleared; Round 3: all Round 2 `APPROVE-WITH-CONDITIONS` conditions + non-blocking polish closed and Step 4 `CableClip` preview SVG generated & embedded)

---

## Objective
Decouple `vibe-cading`'s public geometry boundary, structural protocols, tolerance resolution, CLI/build/MCP tooling, visual-contract SVG rendering, and `engine_api.json` catalog from `cadquery.Workplane` via an immutable, pure-OCP-backed `vibe_cading.geometry.Solid` value object, validated end-to-end across three phased PRs culminating in a native `build123d` pilot part running in a zero-CadQuery CI job.

---

## Architecture / Approach

### Approach chosen

The architecture enforces a strict two-layer separation aligned with human-locked decisions **D1–D4**:

1. **Backend-neutral public boundary** (`vibe_cading.geometry`, `vibe_cading.protocols`, `vibe_cading.print_settings`, `vibe_cading.tools.*`, `vibe_cading.mcp.*`, `build.py`, and all model `.solid` / `.to_cutter()` / `.male()` / `demo()` / `assemble()` surfaces): hides both `cadquery.Workplane` and `OCP.TopoDS.TopoDS_Shape` behind `vibe_cading.geometry.Solid` and `BBox`, so non-OCCT kernels remain architecturally viable at the component boundary.
2. **Zero-copy OCCT internal bridge** (`OCP.TopoDS.TopoDS_Shape` inside `vibe_cading.geometry` and B-Rep analysis tools): enables zero-copy composition across CadQuery, `build123d`, and pure-OCP STEP imports in memory without disk round-trips, while keeping all `OCP.*`, `cadquery`, and `build123d` imports strictly lazy so importing core library modules never drags any CAD kernel into `sys.modules`.

```text
  CadQuery models (_build)         build123d models (_build)         STEP files (.step/.stp)
            │                                 │                                │
            ▼ Solid.from_native()             ▼ Solid.from_native()            ▼ import_step()
  ┌──────────────────────────────────────────────────────────────────────────────────────────┐
  │                       vibe_cading.geometry.Solid  (immutable)                            │
  │   Boundary ops: translate / rotate / mirror / union / cut / intersect / compound         │
  │   Inspection:   bounding_box() -> BBox / volume / center_of_mass / solid_count / solids  │
  │   Mesh & I/O:   tessellate() / export_step() / export_stl() / export_svg() / to_svg()    │
  │   Escape hatch: .to_ocp() / .to_cadquery() / .to_build123d()  (zero-copy TopoDS_Shape)   │
  └────────────┬──────────────────────┬───────────────────────┬──────────────────────────────┘
               │                      │                       │
               ▼                      ▼                       ▼
     Protocols (R3/R5)     Tools & Build Pipeline (R7)    MCP Server (R7/R8)
     PartProtocol          build.py / preview.py          compile_model / inspect_model
     CutterProtocol        view.py / check_topology.py    section_model / check_interference
     Screw/Nut/Joint       dfam_check.py / render_png.py  engine_api.json (schema 1.2)
     HubInterface/WheelFace boolean_diff / surface_diff   (zero cadquery imports anywhere)
```

Below are the definitive architectural resolutions for **OQ1–OQ8** and **R2**:

---

#### Resolution of OQ1 — `Solid` API, `BBox`, Multi-Body Semantics, Immutability, & Interop
- **`Solid` internal representation**: `Solid` uses `__slots__ = ("_shape",)` wrapping a single non-null `OCP.TopoDS.TopoDS_Shape` (`TopoDS_Solid`, `TopoDS_CompSolid`, or `TopoDS_Compound`; in non-watertight STEP imports possibly `TopoDS_Shell`/`Face`). No `OCP.*`, `cadquery`, or `build123d` module is imported at `vibe_cading.geometry` module load — all OCCT imports happen lazily inside methods/helpers.
- **Immutability**: Every rigid transform (`translate`, `rotate`, `mirror`) runs `BRepBuilderAPI_Transform(self._shape, trsf, True)` (`copy=True`) and returns a new `Solid`. Every boolean (`union`, `cut`, `intersect`) deep-copies `other._shape` via `BRepBuilderAPI_Copy` when `self._shape.IsSame(other._shape)` so self-booleans (e.g. `boolean_diff` comparing identical shapes) never fail OCCT's aliasing invariants. `Solid` exposes no mutating methods or writable attributes.
- **Named methods only (no operator overloads)**: `Solid` exposes `.union(other)`, `.cut(other)`, and `.intersect(other)` — **no** `|`, `-`, `&`, `+`, or `*` operator overloads (see *Alternatives rejected*).
- **Explicit `rotate` convention**: `rotate(axis, angle_deg, origin=(0.0, 0.0, 0.0)) -> Solid`, right-hand rule (CCW looking from `+axis` toward `origin`), angle in **degrees**. `axis` accepts `"X"`/`"Y"`/`"Z"` (case-insensitive) or a non-zero 3-tuple `(ax, ay, az)`.
- **Explicit `mirror` convention**: `mirror(plane="XY", origin=(0.0, 0.0, 0.0)) -> Solid`, accepting `"XY"`/`"YX"`/`"XZ"`/`"ZX"`/`"YZ"`/`"ZY"` (case-insensitive) or a non-zero plane normal 3-tuple `(nx, ny, nz)`.
- **Empty & multi-body compound semantics**:
  - `Solid.empty() -> Solid` constructs a valid empty `TopoDS_Compound` (`BRep_Builder().MakeCompound(c)`) for legitimately empty cutters such as `HexVentilationGrille`/`SlottedVentilationGrille` when zero cells fit within bounds (`solid.is_empty is True`, `solid.solid_count == 0`, `solid.volume == 0.0`, `solid.solids() == ()`). `Solid.from_native(empty_wp)` raises `ValueError` so accidental empty workplanes fail fast instead of turning into silent empty solids.
  - `Solid.compound(items: Iterable[Solid]) -> Solid` groups 1+ `Solid` instances into an OCCT `TopoDS_Compound` without boolean union — the canonical constructor for `PrintInPlaceHinge` (`Solid.compound((self.leaf_a, self.leaf_b))`), `RcWheel` (`Solid.compound((self.rim.solid, self.hub.solid.translate((0.0, 0.0, -self.exploded))))`), `ServoMountAssembly` (`Solid.compound((self.base.solid, self.clamp.solid))`), `SlipperGearSteep`, and `view.py --export` multi-part STEP export.
  - `solid.solid_count -> int` counts unique `TopAbs_SOLID` bodies via `TopTools_IndexedMapOfShape` + `TopExp.MapShapes_s` (matching CadQuery's deduplicated `Shape.Solids()`). Single-solid topology assertions in models simplify to `assert result.solid_count == 1`.
  - `solid.solids() -> tuple[Solid, ...]` returns an immutable tuple of individual single-body `Solid` instances.
- **Tessellation return shape**: `solid.tessellate(tolerance: float = 0.03, angular_tolerance: float = 0.1) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]` returns plain Python `(vertices, triangles)` using 3-float tuples (no `cq.Vector`) and 0-based outward-wound triangle index triples (reversing `(1, 3, 2)` on `TopAbs_REVERSED` faces).
- **Native interop (zero-copy `TopoDS_Shape`)**:
  - `Solid.from_native(obj)` is idempotent on `Solid`, accepts `TopoDS_Shape`, `cq.Workplane`, `cq.Shape`, `build123d.Shape`/`BuildPart`/`ShapeList`, or any duck-typed object exposing `.wrapped: TopoDS_Shape`. It checks `"cadquery" in sys.modules` / `"build123d" in sys.modules` before referencing backend types so it **never** triggers a backend import.
  - `.to_ocp() -> TopoDS_Shape`, `.to_cadquery() -> cq.Workplane` (lazy import), `.to_build123d() -> build123d.Shape` (lazy import).
  - `view.py` unwraps `Solid` via `solid.to_ocp()` directly into `ocp_vscode.show(...)` (`ocp_tessellate` tessellates raw `TopoDS_Shape` solids and compounds natively — eliminating `import cadquery` from `view.py`).

---

#### Resolution of OQ2 — Module Layout (`vibe_cading/geometry/`, `vibe_cading/protocols.py`, `cq_utils.py`)
- **`vibe_cading/geometry/`** (new subpackage; excluded from `engine_api.json` in `gen_engine_api.py`):
  - `vibe_cading/geometry/__init__.py` — public re-exports: `Solid`, `BBox`, `GeometryError`, `import_step`, `NAMED_VIEWS`, `DEFAULT_VIEWS`. Zero `OCP`/`cadquery`/`build123d` imports at load time.
  - `vibe_cading/geometry/bbox.py` — frozen `BBox` dataclass + `bbox_from_ocp(shape, *, exact=True)`.
  - `vibe_cading/geometry/solid.py` — `Solid`, `GeometryError`.
  - `vibe_cading/geometry/io.py` — pure-OCP `import_step`, `export_step`, `export_stl`.
  - `vibe_cading/geometry/svg.py` — canonical pure-OCP HLR SVG renderer (`NAMED_VIEWS`, `DEFAULT_VIEWS`, `render_svg`, `export_svg`, string-level `fix_svg_viewport` and `round_svg_coords`).
  - `vibe_cading/geometry/_interop.py` — private zero-copy conversion helpers (`extract_ocp_shape`, `to_cadquery`, `to_build123d`). Only file in `vibe_cading/geometry/` allowlisted for function-local lazy `cadquery`/`build123d` imports.
- **Canonical protocol module (`vibe_cading/protocols.py`) + backwards-compatible re-exports + PEP 562 lazy leaf packages**:
  - Top-level `vibe_cading/protocols.py` is the single canonical home of cross-family protocols: `PartProtocol`, `CutterProtocol`, `ScrewProtocol`, `NutProtocol`, `JointProtocol`, `FastenerDriveProtocol` (aliased as `FastenerDrive`), `ColorSpec = str | tuple[float, float, float]`, and `AssemblyPiece = tuple[Solid, str, ColorSpec]`. Zero `cadquery` or `OCP` imports (`Solid` and `ProfileSpec` imported under `if TYPE_CHECKING:`).
  - Preserve `vibe_cading/__init__.py`'s documented two-level `__init__.py` discipline: **do NOT** eagerly import `print_settings` or `geometry` in `vibe_cading/__init__.py` (preventing `print_settings.load_env_file()` from mutating `os.environ` on bare `import vibe_cading`). Callers import directly from `vibe_cading.geometry`, `vibe_cading.protocols`, and `vibe_cading.print_settings`.
  - Existing family protocol paths stay intact as thin re-exports with zero `cadquery` imports so external contributor imports never break:
    - `vibe_cading/mechanical/protocols.py` re-exports `PartProtocol`, `CutterProtocol`.
    - `vibe_cading/mechanical/screws/protocol.py` re-exports `ScrewProtocol`.
    - `vibe_cading/mechanical/nuts/protocol.py` re-exports `NutProtocol`.
    - `vibe_cading/mechanical/joints/protocol.py` re-exports `JointProtocol`.
  - **PEP 562 lazy leaf `__init__.py` contract** (`__getattr__` + `__all__`, preserving 100% backwards-compatible `from <pkg> import ClassName` ergonomics without eagerly executing sibling CadQuery modules):
    - PR 1 (`T4`): `vibe_cading/mechanical/screws/__init__.py`, `vibe_cading/mechanical/nuts/__init__.py`, `vibe_cading/mechanical/joints/__init__.py` (so importing `mechanical.{screws,nuts,joints}.protocol` never pulls `cadquery`).
    - PR 2 (`T9`): `vibe_cading/mechanical/gears/__init__.py`, `vibe_cading/rc/wheels/__init__.py`, `vibe_cading/rc/wheels/faces/__init__.py` (so importing `gears.base`, `rc.wheels.hub_interfaces`, or `rc.wheels.faces.protocol` never pulls `cadquery`).
    - PR 3 (`T17`): `vibe_cading/mechanical/enclosures/__init__.py` (adding `CableClip`, so importing `vibe_cading.mechanical.enclosures.cable_clip` in zero-CadQuery CI never pulls `cadquery`).
  - Domain-specific protocols stay co-located in their domain modules, updated to `Solid` + `ProfileSpec` with zero `cadquery` imports: `vibe_cading/rc/wheels/hub_interfaces.py` (`HubInterfaceSpec`, `HubInterface`) and `vibe_cading/rc/wheels/faces/protocol.py` (`WheelFace`).
- **`vibe_cading/cq_utils.py` posture**: Retained at `vibe_cading.cq_utils`, explicitly documented in its module docstring and `README.md` as **CadQuery-backend internal utilities** (functions take and return `cq.Workplane` for use inside CadQuery model `_build()` methods; not part of the backend-neutral public API). Keeping the path avoids churn across ~18 CadQuery model modules while preserving clean boundary separation.

---

#### Resolution of OQ3 — Protocol Drift Fixes & Cross-Boundary Native Geometry Elimination
Every drift verified against live source is resolved definitively:

1. **`NutProtocol` + `MetricHexNut(fit=...)` & `to_captive_slot()`**:
   - Keep `NutProtocol.to_cutter(self, profile: ProfileSpec = None) -> Solid` (no `fit` parameter on the base protocol).
   - Keep `fit: str = "captive"` on `MetricHexNut` (matching live `nuts/metric.py:60`, inherited by `MetricNylocNut`) as a documented optional extension kwarg (identical to how `to_captive_slot(...)` is already documented on `NutProtocol`). Because `fit` has a default, `MetricHexNut` is a strict PEP 544 subtype of `NutProtocol` without forcing nonsensical `"press"` semantics onto sliding extrusion `TNut`s. Update `MetricHexNut`, `MetricSquareNut`, and `TNut` — including their public `to_captive_slot(...) -> Solid` methods (`TNut.to_captive_slot` routed through `resolve_profile(profile)`) — to return `Solid` and delegate profile resolution to `resolve_profile(profile)`.
2. **`DiscMagnet` and `BarMagnet` `.pocket()`**:
   - Implement `to_cutter(self, profile: ProfileSpec = None) -> Solid` (delegating to `resolve_profile(profile)`) on both `DiscMagnet` and `BarMagnet` so both satisfy `PartProtocol` + `CutterProtocol`.
   - **Remove `.pocket()`** in the `0.5.0` cutover (consistent with **D3**; live grep confirmed zero callers outside `magnets.py`'s own `demo()`). Update `DiscMagnet.demo()` to call `.to_cutter()`.
3. **`FastenerDrive` (ABC → `Protocol`)**:
   - Replace `FastenerDrive(ABC)` (which carries zero shared implementation and whose own docstring anticipated Phase 5 Protocol conversion) with `@runtime_checkable class FastenerDriveProtocol(CutterProtocol, Protocol)` in `vibe_cading/protocols.py`, aliased as `FastenerDrive` and re-exported from `vibe_cading/mechanical/screws/drives.py` alongside explicit `__all__ = ["FastenerDrive", "HexDrive", "SlottedDrive", "PhillipsDrive", "TorxDrive"]`.
   - `HexDrive`, `SlottedDrive`, `PhillipsDrive`, and `TorxDrive` drop `(FastenerDrive)` inheritance and implement `to_cutter(self, profile: ProfileSpec = None) -> Solid` (accepting `profile` for protocol conformance while continuing to ignore it per `drives.py:62-63`), satisfying both `FastenerDrive` and `CutterProtocol` structurally.
4. **`WheelFace.build_web_solid` (`rear_gusset`)**:
   - Live inspection of `vibe_cading/rc/wheels/faces/monster_beetle.py:231-278` confirmed that `rear_gusset` extends below `Z = 0` to `Z = -g` (`4.5 mm` on `2.2_mt`) and the 6 outer semicircular show-face cutouts (`cut_z0 = -(s.rear_gusset_size + 2.0)`) **intentionally cut through `rear_gusset`**. Moving `rear_gusset` union after `build_web_solid()` would occlude all 6 outer cutouts and break all 6 `RcWheel` visual contracts.
   - Therefore keep `rear_gusset` on `WheelFace.build_web_solid`, retyped strictly backend-neutrally as `Solid | None = None`:
     ```python
     def build_web_solid(
         self, outer_overlap: float = 0.6, rear_gusset: Solid | None = None
     ) -> Solid: ...
     ```
     `WheelRim._build_rear_gusset()` returns `Solid | None`; `MonsterBeetleFace.build_web_solid()` unwraps `rear_gusset.to_cadquery()` (zero-copy `TopoDS_Shape`) before cutting its dual cutout rings, and returns `Solid.from_native(part)`.
5. **`HubInterface` (`HubInterfaceSpec` + `HubInterface` split) & kernel-free screw tables**:
   - Extract `METRIC_SIZES` and `IMPERIAL_SIZES` lookup tables into a pure-data module `vibe_cading/mechanical/screws/constants.py` (re-exported by `screws/metric.py` and `screws/imperial.py` for backwards compatibility), so `hub_interfaces.py` evaluates `METRIC_SIZES["M3"]` / `IMPERIAL_SIZES["4-40"]` at class-definition time with **zero** `cadquery` import.
   - Split `vibe_cading/rc/wheels/hub_interfaces.py` into two `@runtime_checkable` protocols:
     - `HubInterfaceSpec(Protocol)`: the 14 dimensional attributes + 5 pure-math methods (`bolt_positions`, `bolt_clearance_diameter`, `bolt_head_dims`, `bolt_tap_diameter`, `check_hex_clearance`), accepting `profile: ProfileSpec = None` — 100% kernel-free.
     - `HubInterface(HubInterfaceSpec, Protocol)`: adds the 4 live geometry builders returning `Solid`, preserving exact live signatures (`build_hub_body(self, thickness: float) -> Solid`, `build_hub_interlock(self, overlap: float = 0.5) -> Solid`, `build_barrel_pocket_cutter(self, profile: ProfileSpec = None) -> Solid`, `build_barrel_boss_ring(self, web_thickness: float, profile: ProfileSpec = None) -> Solid`).
   - `Basher6BoltInterface` and `SlwInterface` lazy-import `cadquery` inside `_build_six_lobe_prism` / `build_*` and return `Solid.from_native(...)`; `cut_bolt_clearance_circle(part: Solid, hub_interface: HubInterfaceSpec, depth: float, profile: ProfileSpec = None) -> Solid` and `cut_bolt_counterbore_circle(part: Solid, hub_interface: HubInterfaceSpec, entry_z: float, shaft_depth: float, profile: ProfileSpec = None) -> Solid` lazy-import `ClearanceHole`/`CounterboreHole` inside the function body and operate directly on `Solid`. Importing `vibe_cading.rc.wheels.hub_interfaces` pulls **zero** `cadquery` or `OCP`.
   - `hub_interfaces.resolve_profile` delegates directly to `vibe_cading.print_settings.resolve_profile`.
6. **`Gear` pure-math vs backend builder split (`vibe_cading/mechanical/gears/base.py`)**:
   - Remove `import cadquery as cq` from `vibe_cading/mechanical/gears/base.py` completely.
   - `Gear.solid` abstract property returns `Solid` (concrete gears `SpurGear`, `HelicalGear`, `RackGear`, `BevelGear` satisfy `PartProtocol`).
   - Pure-math classmethods (`involute_tooth_profile_2d`, `gear_blank_with_teeth_2d`, `center_distance_to`, `from_iso`) remain pure Python `math`.
   - `Gear.bore_cutter(cls, bore: Bore | float, face_width: float, overcut: float = 0.1) -> Solid` builds the extruded bore polygon directly in **pure OCP** (`BRepBuilderAPI_MakePolygon` → `BRepBuilderAPI_MakeFace` → `BRepPrimAPI_MakePrism`, lazy-imported) so both CadQuery and `build123d` gears can invoke it with zero CadQuery installed.
   - `Gear.mesh_with(self, other: Gear, phase: float = 0.0) -> tuple[Solid, Solid]` uses `other.solid.rotate("Z", other_rot).translate((cd, 0.0, 0.0))` — completely backend-agnostic.
7. **`Shaft.to_cutter` (`vibe_cading/lego_adapters/servos/shaft.py`)**:
   - Change signature to:
     ```python
     def to_cutter(
         self,
         profile: ProfileSpec = None,
         *,
         clearance: float | None = None,
         extend_up: float = 0.0,
         extend_down: float = 0.0,
     ) -> Solid:
     ```
     When `clearance is None`, uses `resolve_profile(profile).free.radial` (equals `0.15 mm` under `fdm_standard` — exact numerical parity with the previous default). Explicit `clearance` overrides the profile. Now conforms strictly to `CutterProtocol` (live grep confirmed zero existing callers passing positional `clearance`).
8. **`Bearing` multi-cutter documentation & `blind_pocket_dims` (`vibe_cading/mechanical/bearings.py`)**:
   - `Bearing` implements `PartProtocol` (`.solid -> Solid`); `outer_pocket(self, profile: ProfileSpec = None, fit: _FitGradeName = "press") -> Solid`, `shaft_cutter(self, profile: ProfileSpec = None) -> Solid`, and `blind_pocket_dims(..., profile: ProfileSpec = None, ...)` all route through `resolve_profile(profile)` (fixing the latent `str` profile `AttributeError` crash in all three methods). Documented explicitly on `Bearing`, `vibe_cading/protocols.py`, and `tests/test_protocols.py` as an intentional multi-cutter component outside single-cutter `CutterProtocol`.
9. **`holes.py` (all 7 classes) two-tier precedence, `.tolerance` property, & `PrintInPlaceHinge` `profile=None` default**:
   - Update all 7 classes in `vibe_cading/mechanical/holes.py` (`ClearanceHole`, `CounterboreHole`, `TeardropHole`, `SlottedHole`, `TaperedHole`, `Keyhole`, `CaptiveNutPocket`) from `profile: ToleranceProfile | str = "fdm_standard"` to `profile: ProfileSpec = None`, preserving two-tier constructor-vs-call-time precedence by storing `self._profile = profile`, updating all 7 `@property def tolerance(self) -> ToleranceProfile` properties to return `resolve_profile(self._profile)` (preventing `NoneType` crashes in `.solid`), and evaluating `resolve_profile(self._profile if profile is None else profile)` inside `.to_cutter(profile=None)` (so `ClearanceHole(3.0, 5.0, profile="cnc").to_cutter()` honors `"cnc"` even when `PRINT_PROFILE="petg"`).
   - Update `PrintInPlaceHinge.__init__` (`vibe_cading/mechanical/hinge.py:63-65`) to use `resolve_profile(profile)` instead of `get_profile("fdm_standard")`, and type `self.leaf_a: Solid`, `self.leaf_b: Solid`.
   - **Verified zero visual-contract impact**: `check_visual_contract_freshness.py:102` pins `os.environ["PRINT_PROFILE"] = "fdm_standard"` prior to imports, and CI leaves `PRINT_PROFILE` unset (defaulting to `"fdm_standard"`), so `resolve_profile(None)` yields the exact `fdm_standard` values across all 42 registered contracts. Two existing tests (`tests/test_cutter_overcut.py:155-160` and `tests/test_hinge.py:184-189`) mixed default construction with an explicit `get_profile("fdm_standard")` comparison — both are updated to pass `profile=prof` explicitly so they stay immune to a contributor's local `.env`.

---

#### Resolution of OQ4 — Eager vs Lazy `.solid` Policy
- **Existing ~79 model classes**: Preserve each class's current build timing during Phase 2. Eager classes (~53, many of which run geometric validation assertions during `__init__` such as `PrintInPlaceHinge` margin checks and `MonsterBeetleFace` cutout-clip checks) wrap their `_build()` return value via `self._solid: Solid = Solid.from_native(self._build())` (or return `Solid` directly from `_build()`). Existing lazy classes (~26) return `Solid` from `@property def solid`.
- **Convention for all new & substantially refactored classes** (demonstrated by Phase 3's `CableClip`):
  1. Perform pure-math parameter validation eagerly in `__init__` (no CAD kernel invocation in `__init__`).
  2. Cache lazy B-Rep construction behind `@property def solid(self) -> Solid` (`if self._solid is None: self._solid = self._build(); return self._solid`).
  This keeps instantiation cheap for pure-math/cutter callers and makes repeated `.solid` property reads `O(1)` because `Solid` is immutable.

---

#### Resolution of OQ5 — `demo()` / `assemble()` Contract & Multi-Body `view.py --export`
- **Canonical signature**: Keep 3-tuples `(solid, name, color)` — aliased in `vibe_cading/protocols.py` as `ColorSpec = str | tuple[float, float, float]` and `AssemblyPiece = tuple[Solid, str, ColorSpec]` (preserving both CSS color strings used by `demo()`/`assemble()` and normalized RGB 3-tuples accepted by `model_loader.py` / `render_png.py` / `gen_gallery.py`) — across all 29 `demo(cls, **kwargs)` classmethods and 2 `assemble(...)` modules (`poweredup_hub/assembly.py`, `rc/wheels/assembly.py`). No new `AssemblyItem` wrapper class is introduced (preserves 3-tuple destructuring across all tools/tests and avoids polluting `engine_api.json`).
- **Multi-body STEP export in `view.py --export`**: Replace the destructive boolean `.union()` loops in `view_multiple`, `view_demo`, and `view_assembly` (`vibe_cading/tools/view.py:285-290, 344-348, 394-398`) with `Solid.compound(solids).export_step(export)`. Distinct assembly parts (e.g., `WheelRim` + `WheelHub`, `Housing` + `Cover` + `Tray` + `StrapCap`) now export as a proper multi-body STEP compound rather than fusing or failing on tangent mating faces.
- **`model_loader.py` consolidation**: Replace `pieces_to_workplane` with `pieces_to_solid(pieces: list[AssemblyPiece]) -> Solid` (returning `pieces[0][0]` for 1 piece, or `Solid.compound(s for s, _, _ in pieces)` for N pieces). `load_target_pieces`, `explode_pieces`, and `load_target_solid` operate exclusively on `Solid` (using `import_step` for `.step`/`.stp`, `solid.solids()` for multi-body `--explode`, and `solid.translate(...)`).

---

#### Resolution of OQ6 — `engine_api.json` Schema `1.2` & `vibe_cading/geometry/` Exclusion
- **Subtree exclusions**: `vibe_cading/tools/gen_engine_api.py` passes `exclude=[repo_root / "vibe_cading" / "mcp", repo_root / "vibe_cading" / "geometry"]` to `extract_classes(...)`. `Solid`, `BBox`, and `GeometryError` are runtime boundary types, never parametric model classes, and MUST NOT appear in `engine_api.json`.
- **Minor additive schema bump (`SCHEMA_VERSION = "1.1" -> "1.2"`)**:
  - Top-level JSON keeps its live keys (`{"schema_version": "1.2", "classes": [...]}`), and every `ClassRecord` keeps its live keys (`{"module", "name", "fqn", "doc", "constructors", "result_accessor"}`) plus one always-present additive `"capabilities"` key (immediately after `"result_accessor"`): a canonically ordered `list[str]` subset of `["solid", "cutter", "male"]`.
  - **Intra-repo cross-module AST inheritance resolution**: `extractor.py` resolves base classes across all already-parsed AST modules in memory (using module import maps + the extracted AST class table — strictly pure stdlib, zero runtime imports!) AND checks both `@property def solid` and `self.solid = ...` assignments in `__init__` (while `T10` also converts `parts/arrma_vorteks_223s/motor_mount_plate.py` to `@property def solid`). This ensures cross-file subclasses like `HelicalGear(SpurGear)` (`vibe_cading/mechanical/gears/helical.py`) inherit `capabilities: ["solid"]` and `result_accessor: ".solid"` accurately.
  - `result_accessor` is derived accurately from `capabilities` (removing the old fallback that stamped `".solid"` on classes with zero properties):
    - `"solid"` in `capabilities` → `".solid"`
    - else `"cutter"` in `capabilities` → `".to_cutter()"` (fixes `HexDrive`, `SlottedDrive`, `PhillipsDrive`, `TorxDrive`, `HeatSetInsert`)
    - else `"male"` in `capabilities` → `".male()"`
    - else → `None` (`null` in JSON; accurately classifies `ToleranceProfile`, `FitGrade`, `WheelSpec`, `RoundBore`/`HexBore`/`DBore`/`KeyedBore`, `LatchGeometry`, and tool dataclasses)
  - `validate_engine_api.py` imports `SCHEMA_VERSION` (`"1.2"`) in lockstep, enforces exact `capabilities` ↔ `result_accessor` consistency, rejects `vibe_cading.geometry.*` / `vibe_cading.mcp.*` FQNs, and suppresses the `"null result_accessor"` warning when `capabilities == []` (explicitly recognized non-geometry data carrier).
  - `extractor.py` keeps its exact pure-stdlib import set (`ast`, `sys`, `collections`, `dataclasses`, `pathlib`) so `test_extractor_imports_are_pure_stdlib` stays green.
  - `vibe_cading/mcp/tools.py` remains `TOOL_CONTRACT_VERSION = "1.1"`: `list_engine_classes` projection is unchanged; `query_engine_class` returns the full record verbatim (automatically surfacing `"capabilities"`, accurate `"result_accessor"`, and `"engine_api_schema_version": "1.2"`).

---

#### Resolution of OQ7 — Packaging, CI, Docker, Tooling Integration, & Phase 3 `build123d` Pilot
- **Packaging (`pyproject.toml`)**:
  - Keep `"cadquery"` in `[project].dependencies` for `0.5.x` so `pip install vibe_cading` continues working out-of-the-box for the ~80 CadQuery-implemented models.
  - Add `[project.optional-dependencies]` entry `build123d = ["build123d>=0.12,<1.0"]` alongside `mcp = ["mcp>=1,<2"]`.
  - Document zero-CadQuery `build123d` installation (`pip install --no-deps vibe_cading && pip install "build123d==0.12.0"`) and defer removing `cadquery` from default `dependencies` until a future release when the core catalog is predominantly migrated.
- **Zero-CadQuery CI job (`.github/workflows/ci.yml` + `requirements-ci-build123d.txt`)**:
  - Pin `requirements-ci-build123d.txt` to `build123d==0.12.0`, `pytest`, `numpy` (**no** `cadquery`, **no** `cadquery-ocp`, **no** `vtk`). `build123d==0.12.0` pulls `cadquery-ocp-novtk>=7.9,<8.0` — matching `cadquery==2.8.0`'s OCCT 7.9 ABI so HLR SVG rendering and OCCT B-Rep bindings behave identically across both backend jobs.
  - Add parallel CI job `test-build123d` setting `VIBE_EXPECT_NO_CADQUERY=1` and executing:
    1. Pure-OCP / zero-CadQuery pytest suite: `tests/test_geometry.py`, `tests/test_backend_isolation.py`, `tests/test_build123d_pilot.py`, `tests/test_tolerance_profile.py`, `tests/tools/test_surface_diff.py`, `tests/tools/test_dfam_check.py`, and `tests/mcp/test_tools.py` (with top-level `cadquery` imports removed from `test_surface_diff.py` and `test_dfam_check.py`, CadQuery-model cases guarded with `pytest.importorskip("cadquery")`, and un-skipped zero-CadQuery MCP tests exercising `CableClip` and STEP files).
    2. `python3 vibe_cading/tools/check_visual_contract_freshness.py --backend build123d` (verifying `CableClip`'s committed visual contract in CI!).
- **Multi-target Dockerfile (`docker/Dockerfile`)**:
  - Split cleanly into stages:
    - `FROM python:3.11-slim AS base` (system packages, `gh`, non-root user creation — **stays `root`**, no `USER` directive in `base`).
    - `FROM base AS build123d` (`RUN pip install --no-cache-dir build123d==0.12.0 ocp_vscode` as `root`, followed by `USER ${USERNAME}` at the end of the stage).
    - `FROM base AS cadquery` (final default stage: `RUN pip install --no-cache-dir cadquery==2.8.0 ocp_vscode` as `root`, followed by `USER ${USERNAME}` at the end of the stage).
  - Plain `docker build` / `docker compose` remains 100% backwards-compatible while `--target build123d` builds a clean zero-CadQuery image with system site-packages world-readable and zero `OCP` namespace clobbering.
- **Integration with in-flight `feat/agent-self-verify-tooling` tools**:
  - `dfam_check.py`: Migrate all 7 checks (`topology`, `C1`–`C5`) to pure OCP + `Solid` (using `TopTools_IndexedMapOfShape`, `BRepAdaptor_Surface`, `BRepGProp_Face(face).Normal(u, v, p, vn)` which handles `TopAbs_REVERSED` natively, `BRepTools.OuterWire_s`, `BRepPrimAPI_MakeBox`, and internal `_tessellate_occ_shape`). Zero `cadquery` import — runs cleanly in both `test` and `test-build123d` CI jobs.
  - `render_png.py`: Migrate `_build_polydata_normals` to call `as_solid(obj).tessellate(0.02, 0.2)` — zero `cadquery` import. Guard `import vtk` with an actionable `ImportError` when `vtk` is absent (e.g. `cadquery-ocp-novtk` environments).
  - `preview.py`, `model_loader.py`, `mcp/tools.py`: All operate on `Solid` (using canonical pure-OCP `Solid.export_svg()` / `export_step()` / `export_stl()`, `Solid.compound()`, `Solid.bounding_box()`, `Solid.rotate()`, `Solid.translate()`). Zero `cadquery` imports anywhere in `vibe_cading/tools/`, `vibe_cading/mcp/`, or `build.py`.
- **Phase 3 `build123d` pilot part — `CableClip` (`vibe_cading/mechanical/enclosures/cable_clip.py`)**:
  - Real parametric snap-in saddle cable clip authored natively in `build123d` (with lazy `import build123d as bd` inside `_build()` and `to_cutter()`, plus PEP 562 lazy `vibe_cading/mechanical/enclosures/__init__.py`, so `tests/test_imports.py` passes in CadQuery-only CI and `import vibe_cading.mechanical.enclosures.cable_clip` passes in zero-CadQuery CI).
  - Implements both `PartProtocol` (`.solid -> Solid`, cached lazy build with pure-math `__init__` validation) and `CutterProtocol` (`.to_cutter(profile=None) -> Solid` with two-tier precedence `resolve_profile(self._profile if profile is None else profile)`, producing two mounting-screw through-cutters of diameter `mount_hole_diameter + 2.0 * prof.free.radial` with `_THROUGH_OVERCUT = 100.0 mm`, or `Solid.empty()` when `mount_hole_diameter == 0`).
  - Engineered to pass every `dfam-fdm` rule (`O1–O3`, `OH1–OH5`, `M1–M4`, `B1–B3`, `F1–F3`, `S1–S3`, `H1–H3`, `C1–C6`) in default PLA (`n = 0.40 mm`, `e = 0.45 mm`, `h = 0.20 mm`): extruded along `+Z` (`Z ∈ [0, width]`), raised central stem with S3 re-entrant fillets (`r_fillet = min(0.80, 0.45 * stem_height) = 0.80 mm`), compliant `3e = 1.35 mm` C-arms with full-round semicircular tips (`W_throat = 5.544 mm < 6.0 mm`, verified Winkler inner-fiber strain `1.42% < 1.5%` PLA elastic limit), `6e = 2.70 mm` mounting flange with M3 socket-head clearance and 45° teardrop mounting bores along `Y`, and `0.20 mm × 45°` accepted B1 bed-face chamfer.
  - **NOT registered in `build.toml`** (per R11 / `vibe/INSTRUCTIONS.md`). Step 4 preview SVG embedded below (`docs/design_plans/2026-12-15-backend-agnostic-api_cable_clip_preview_iso_ne.svg`); promoted in PR 3 `T17` to the authoritative visual contract in `visual_contracts.toml` under `backend = "build123d"` and verified in `test-build123d`.

---

#### Resolution of OQ8 — Phased 3-PR Delivery Sequence
All implementation branches fork cleanly from `main` **after** `feat/agent-self-verify-tooling` lands (or in an isolated worktree rebased onto post-merge `main`):

| PR | Scope | Version bump | Merge gate |
|---|---|---|---|
| **PR 1** (Phase 1) | `vibe_cading/geometry/` (`Solid`, `BBox`, pure-OCP STEP/STL/SVG), `print_settings.resolve_profile`, `vibe_cading/protocols.py` (+ re-exports & PEP 562 lazy `screws`/`nuts`/`joints` `__init__.py`), all `vibe_cading/tools/` + `build.py` + `vibe_cading/mcp/tools.py` migrated onto `Solid` (with transitional `Solid.from_native()` in loader/view/gallery), PR 1-scoped `check_backend_isolation.py` + CI lint hook, `gen_engine_api.py` `geometry/` exclusion, `tests/test_geometry.py`, `tests/test_backend_isolation.py`, `tests/test_view_export.py`, zero-CQ cleanup of `test_surface_diff.py` & `test_dfam_check.py` | None (`engine_api.json` unchanged) | 42/42 registered visual contracts 0-byte drift on pure-OCP SVG renderer; `build.py --check-topology` 19/19; `check_backend_isolation.py` + `check_mcp_import_isolation.py` pass; full `pytest` green |
| **PR 2** (Phase 2) | All OQ3 protocol drift fixes (`screws/constants.py`, `hub_interfaces.py`, `gears/base.py`, `bevel.py`, `helical.py`, `holes.py` `.tolerance` + two-tier precedence, `bearings.py` incl. `blind_pocket_dims`, `magnets.py`, `hinge.py`, `shaft.py`, `drives.py` + `__all__`, `nuts/*` incl. `to_captive_slot()`, full `resolve_profile` sweep with RC material carve-outs, PEP 562 lazy `gears`/`wheels`/`faces` `__init__.py`); clean pre-1.0 cutover of all ~80 `.solid` / 30 `.to_cutter()` / 2 `.male()` / 29 `demo()` / 2 `assemble()` models (incl. `MotorMountPlate` `@property def solid` & `PcbStandoffs` `Solid.empty()`) to `Solid`; strict `Solid` checks in `model_loader.py` & `test_protocols.py`; expand `check_backend_isolation.py` Layer A to `screws/constants.py`, `gears/base.py`, `faces/protocol.py` and Layer B to those three + `hub_interfaces.py`; all ~30 test files + 4 `examples/*.py` migrated; `engine_api.json` schema `1.1 -> 1.2` (with cross-module AST inheritance) + `validate_engine_api.py`; real R13 reference docs refreshed | `0.4.3 -> 0.5.0` | Full `pytest`, `build.py --check-topology` (19/19), 42/42 registered visual contracts 0-byte drift, `check_reference_conformance.py`, `gen_engine_api.py --check` + `validate_engine_api.py`, `check_backend_isolation.py`, `check_doc_links.py`, all 4 `examples/*.py` run clean |
| **PR 3** (Phase 3) | `CableClip` native `build123d` pilot (`vibe_cading/mechanical/enclosures/cable_clip.py`, PEP 562 lazy `enclosures/__init__.py`), optional `backend` field in `visual_contracts.toml` + `--backend` filter in `check_visual_contract_freshness.py` (`--update` aware) + `CableClip` visual contract + D4 cross-backend golden SVG fixture, `pyproject.toml` `[build123d]` extra, `requirements-ci-build123d.txt`, `test-build123d` zero-CadQuery CI job, multi-target `docker/Dockerfile`, `tests/test_build123d_pilot.py`, regenerated `engine_api.json`, `docs/print-tolerances.md` `CableClip` row | `0.5.0 -> 0.5.1` | Both `test` (CadQuery-only) and `test-build123d` (zero-CadQuery) CI jobs pass; D4 golden SVG byte-identical across both backends; `check_visual_contract_freshness.py --backend cadquery` (42/42) and `--backend build123d` (CableClip) pass; `CableClip` passes all 7 `dfam_check --strict-grid` checks, 3D C6 kinematic booleans, `check_topology`, `boolean_diff`, `surface_diff`, `section_slicer`, `mcp.compile_model`; `engine-api` workflow green |

---

#### Canonical Pure-OCP HLR SVG Renderer Contract (R2)
`vibe_cading/geometry/svg.py` replaces CadQuery's `cadquery/occ_impl/exporters/svg.py` directly on `OCP` with **zero `cadquery` import**, guaranteeing **0-byte drift** across all **42** registered `visual_contracts.toml` contracts (43 tracked `.svg` files total, 1 coverage-exempt assembly SVG):

1. **HLR projection setup**:
   - Instantiate `hlr = HLRBRep_Algo()`, call `hlr.Add(occ_shape)`.
   - Construct `coord_sys = gp_Ax2(gp_Pnt(), gp_Dir(*projection_dir))` and `projector = HLRAlgo_Projector(coord_sys)` (or `HLRAlgo_Projector(coord_sys, focus)` if `focus is not None`).
   - Execute `hlr.Projector(projector); hlr.Update(); hlr.Hide()`.
2. **Exact layer extraction order** (via `hlr_shapes = HLRBRep_HLRToShape(hlr)`):
   - Visible shapes (appended in order when `not s.IsNull()`): `VCompound()`, `Rg1LineVCompound()`, `OutLineVCompound()`.
   - Hidden shapes (appended in order when `not s.IsNull()`): `HCompound()`, `OutLineHCompound()`.
3. **3D curve recovery**: Call `BRepLib.BuildCurves3d_s(el, 1e-6)` on every non-null compound in `visible` and `hidden` (required by OCCT before curve discretization; tolerance `1e-6` matches `cadquery.occ_impl.shapes.TOLERANCE`).
4. **Deduplicated edge iteration & curve discretization**:
   - For each compound in `visible` and `hidden`, collect edges using `TopTools_IndexedMapOfShape` + `TopExp.MapShapes_s(compound, TopAbs_EDGE, edge_map)` (1..`edge_map.Extent()`), casting with `TopoDS.Edge_s(...)` and skipping edges where `BRep_Tool.Degenerated_s(edge)` is `True`.
   - For each edge, construct `curve = BRepAdaptor_Curve(edge)` and discretize via `GCPnts_QuasiUniformDeflection(curve, 1e-3, curve.FirstParameter(), curve.LastParameter())`.
   - If `points.IsDone()` and `points.NbPoints() > 0`: emit `f"M{p1.X()},{p1.Y()} "` followed by `f"L{pi.X()},{pi.Y()} "` for `i = 2..NbPoints()` (preserving trailing space and full float repr before viewport calculation).
5. **2D framing bounds, stroke width, & XML template**:
   - Build a `TopoDS_Compound` containing `hidden + visible` via `BRep_Builder().MakeCompound` + `Add`, and compute its 2D bounding box with `BRepBndLib.AddOptimal_s(compound, bnd_box)`.
   - Compute `unitScale`, `xTranslate`, `yTranslate` identically to CadQuery 2.8.0 (`bb_scale = 0.75`, `marginLeft = 200.0`, `marginTop = 20.0`, `width = 400.0`, `height = 400.0`, `strokeColor = (0, 0, 0)`, `hiddenColor = (160, 160, 160)`).
   - **Exact `stroke_width` & `stroke-dasharray` rule** (matching `cadquery/occ_impl/exporters/svg.py:25, 267-269, 293`): if `stroke_width == -1.0`, compute `stroke_width = 1.0 / unitScale`; otherwise preserve `stroke_width` verbatim (`0.25` by default). Emit `stroke-dasharray="{stroke_width},{stroke_width}"` on the hidden-lines `<g>` tag (producing `stroke-dasharray="0.25,0.25"` for default `0.25`) and preserve exact XML indentation, group attributes, and `\t\t\t<path d="%s" />\n` formatting.
6. **String-level viewport fitting & coordinate rounding** (consolidated into `vibe_cading/geometry/svg.py`, with thin `Path`-mutating compatibility wrappers `_fix_svg_viewport(svg_path)` and `_round_svg_coords(svg_path)` retained in `preview.py`):
   - When `fix_viewport=True` (default): `fix_svg_viewport(text: str) -> str` computes exact pixel bounds across all full-precision `d="..."` coordinate pairs with `pad = 10`, patches `width="{vb_w:.0f}"`, `height="{vb_h:.0f}"`, and inserts `viewBox="{vb_x:.1f} {vb_y:.1f} {vb_w:.1f} {vb_h:.1f}"` on `<svg ...>`.
   - When `round_dp is not None` (default `3`): `round_svg_coords(text: str, dp: int = 3) -> str` rounds decimal tokens inside `d="..."` to `dp` decimal places (`rstrip("0").rstrip(".")`), leaving `transform(...)` and `viewBox` at full computed precision.

---

### Coordinate system
- **Library-wide datum contract (unchanged)**: Every `Solid` uses right-handed Cartesian coordinates in **millimetres (mm)** with the component's primary mating face, rotation axis, or bed-contact plane anchored at `(0, 0, 0)`.
- **Phase 3 `CableClip` datum**:
  - `X = 0`: symmetry plane of the cable saddle, raised central stem, and mounting ears (`±X` spans `±(r_outer + flange_length)` = `±13.50 mm` at defaults).
  - `Y = 0`: flat rear mounting plane (fastens against host enclosure wall); mounting flange spans `Y ∈ [0, flange_thickness]` (`0..2.70 mm`), raised central stem rises across `Y ∈ [flange_thickness, flange_thickness + stem_height]` (`2.70..4.50 mm`) with `r_fillet = min(0.80, 0.45 * stem_height) = 0.80 mm` S3 fillets at both ends, and the circular C-clip saddle rises into `+Y` centered at `(0, flange_thickness + stem_height + r_outer)` = `(0, 9.00 mm)` (`Y_max = 11.33 mm`).
  - `Z = 0`: flat print-bed bottom face (with a `0.20 mm × 45°` accepted B1 elephant's-foot chamfer around the bottom perimeter); the clip extrudes upward along `+Z` to `Z = width` (`10.00 mm`) so FDM perimeter layers run continuously around the C-clip flex arms.
  - `CableClip.to_cutter(profile=None)` resolves tolerances with two-tier precedence `resolve_profile(self._profile if profile is None else profile)` and produces two horizontal cylindrical mounting-screw through-cutters centered at `(±ear_x, 0, width / 2)` (`ear_x = r_outer + flange_length / 2 = 9.00 mm`), diameter `d_hole = mount_hole_diameter + 2.0 * prof.free.radial` (`3.30 mm` on `fdm_standard`), extending along `Y ∈ [-100, +100]` (`_THROUGH_OVERCUT = 100.0 mm`), or `Solid.empty()` when `mount_hole_diameter == 0`.

### Visual contract (CAD tasks)
- **Phases 1 & 2 (Architecture & API Cutover)**: Zero existing model geometry changes. All **42** registered contracts in `visual_contracts.toml` (43 tracked `.svg` files total, 1 coverage-exempt assembly SVG) MUST remain **byte-for-byte identical** under `python3 vibe_cading/tools/check_visual_contract_freshness.py` when rendered through the new pure-OCP `vibe_cading.geometry.svg` emitter.
- **Phase 3 (`CableClip` pilot part — Step 4 Visual Preview & D4 Cross-Backend Proof)**:
  - **Step 4 preview SVG (generated from finalized default `CableClip` geometry, passing 7/7 `dfam_check --strict-grid` and all 4 3D C6 kinematic booleans):**

  ![Design preview — CableClip iso_ne](2026-12-15-backend-agnostic-api_cable_clip_preview_iso_ne.svg)

  *(Stored under `docs/design_plans/` during Steps 3.5–4 and PR 1–2 so it never trips `visual_contracts/*_design_*.svg`'s coverage gate before `CableClip` lands in PR 3. In PR 3 `T17`, `@developer` regenerates the authoritative contract from the native `build123d` implementation at `visual_contracts/2026-12-15-backend-agnostic-api_design_iso_ne.svg` and registers it in `visual_contracts.toml` under `backend = "build123d"`.)*
  1. **Committed `CableClip` visual contract**: Add an optional `backend = "cadquery" | "build123d"` field (default `"cadquery"`) to `visual_contracts.toml` and a `--backend {all,cadquery,build123d}` filter to `check_visual_contract_freshness.py` (filtering both freshness checks and `--update`). CI enforces `--backend cadquery` (42/42) in `build-and-contracts` and `--backend build123d` (`CableClip`) in `test-build123d` — keeping coverage 100% closed with zero exemptions.
  2. **D4 Cross-Backend Byte-Identity Proof**: Commit a canonical golden SVG fixture `tests/fixtures/canonical_box_with_hole_iso_ne.svg` (`20 × 12 × 8 mm` box centered in XY on `Z ∈ [0, 8]` with a `Ø6 mm` through-hole at `(0, 0)`). Both the CadQuery CI job (`tests/test_geometry.py`, building in CadQuery) and the zero-CadQuery CI job (`tests/test_build123d_pilot.py`, building in `build123d`) assert **exact byte equality** of `.to_svg("iso_ne")` against that same fixture — proving `CQ_bytes == golden_bytes == build123d_bytes` on every CI run.

### Alternatives rejected
- **OQ1 — CadQuery compatibility shims on `Solid` (`.val()`, `.solids().vals()`, `.val().BoundingBox()`)**: Rejected per **D3**. Proxy shims perpetuate CadQuery's stateful stack idioms, confuse OSS contributors about the canonical API, and make backend-neutrality cosmetic rather than real.
- **OQ1 — Operator overloads (`|` / `-` / `&` or `+` / `-` / `*`) on `Solid`**: Rejected because CadQuery (`+`/`-`/`*`) and `build123d` (`+`/`-`/`&`) disagree on intersection, while Python sets use `|`. Named methods (`union`, `cut`, `intersect`) are unambiguous across both communities and avoid precedence traps.
- **OQ1 — Exposing `TopoDS_Shape` or `BRep*` types in public protocols**: Rejected per **D2**. Keeping `Solid` opaque at the public boundary allows a future non-OCCT kernel (e.g. `manifold3d`) without breaking public protocol signatures.
- **OQ2 — Eagerly re-exporting `Solid`/`resolve_profile` from `vibe_cading/__init__.py`**: Rejected because `print_settings.py:136` executes `load_env_file()` at import time, mutating `os.environ` on bare `import vibe_cading` and contradicting the documented two-level `__init__.py` discipline (`vibe_cading/__init__.py:19-23`).
- **OQ2 — Relocating `vibe_cading/cq_utils.py` into `vibe_cading/backends/cadquery/utils.py`**: Rejected for `0.5.0` because it causes wide import churn across ~18 CadQuery model files with zero runtime benefit; documenting `cq_utils.py` explicitly as CadQuery-backend internal helpers achieves the same architectural clarity at minimal diff cost.
- **OQ3 — Moving `rear_gusset` union out of `WheelFace.build_web_solid` into `WheelRim._build()`**: Rejected after inspecting `monster_beetle.py:231-278`: the 6 outer semicircular show-face cutouts intentionally pierce `rear_gusset` down to `Z = -(rear_gusset_size + 2.0)`. Unioning `rear_gusset` after `build_web_solid` would block the cutouts and corrupt all 6 `RcWheel` visual contracts.
- **OQ3 — Adding `fit` to `NutProtocol` or keeping `.pocket()` alias on magnets**: Adding `fit="press"` to `NutProtocol` forces meaningless semantics on sliding `TNut`s; keeping `.pocket()` preserves dead pre-1.0 duplicate API with zero external callers.
- **OQ4 — Mass-converting all 53 eager model classes to lazy `.solid` in Phase 2**: Rejected because multiple eager classes (`PrintInPlaceHinge`, `MonsterBeetleFace`, `WheelRim`, `WheelHub`) perform geometric validation assertions inside `__init__` (tested by `pytest.raises(ValueError)` without reading `.solid`). Splitting geometry validation out of 53 constructors adds high regression risk for zero functional gain in the `0.5.0` cutover.
- **OQ5 — Introducing an `AssemblyItem` dataclass for `demo()` / `assemble()`**: Rejected because all 31 producers and 5 tool consumers already unpack `(solid, name, color)` 3-tuples; a new public class adds boilerplate and `engine_api.json` exclusion maintenance without meaningful ergonomic gain over the `AssemblyPiece = tuple[Solid, str, ColorSpec]` type alias.
- **OQ6 — Excluding `vibe_cading/tools/` from `engine_api.json` in schema `1.2`**: Deferred to keep schema `1.2` strictly additive (zero removed FQNs); existing tool dataclasses are accurately marked `result_accessor: null, capabilities: []` instead of falsely claiming `".solid"`, while brand-new `vibe_cading/geometry/` is excluded from day one.
- **OQ7 — Co-installing `cadquery` and `build123d` in a single CI venv or Dockerfile stage**: Rejected because upstream `cadquery==2.8.0` (`cadquery-ocp` with `OCP.IVtk*`) and `build123d` (`cadquery-ocp-novtk` without `IVtk*`) clobber the shared `OCP` namespace on naive `pip install`, and `build123d==0.14.0` requires OCCT 8.0 (`cadquery-ocp-novtk>=8.0`). Separate CI jobs + multi-target Dockerfile (`cadquery` vs `build123d`) avoid duct-tape overrides and prove genuine zero-CadQuery execution.
- **OQ7 — Removing `cadquery` from `pyproject.toml` default `dependencies` in `0.5.0`**: Rejected because ~80 of 81 shipped models still build with CadQuery in `0.5.0`; dropping it would break `pip install vibe_cading` out-of-the-box. Revisit when the majority of core models no longer depend on CadQuery.
- **OQ8 — Single monolithic PR for Phases 1–3**: Rejected because combining foundation, 110+ file model/test cutover, and new `build123d` CI/Docker/pilot in one diff obscures review and slows CI debugging. Three sequenced PRs keep each diff cohesive, independently revertible, and provably green at every merge.


---

## Dimension Table

Phases 1 and 2 introduce **zero** dimensional changes to existing library models (verified by 42/42 byte-identical registered visual contracts and `build.py --check-topology` 19/19). The table below specifies the parametric geometry for the Phase 3 `build123d` pilot part, `CableClip` (`vibe_cading/mechanical/enclosures/cable_clip.py`), designed for default **PLA** (`n = 0.40 mm`, `e = 0.45 mm`, `h = 0.20 mm`, `θ_max = 45°`):

| Dimension | Default / Formula | Valid Range / Invariant | Source / DfAM Justification |
|---|---|---|---|
| `cable_diameter` | `6.0 mm` | `>= 2.0` | Nominal cable outer diameter (user parameter; at `cable_diameter = 2.0 mm` under `fdm_standard`, pair with `opening_ratio < 0.8696`, e.g. `0.80`, to satisfy the retention guard) |
| `width` | `10.0 mm` | `>= d_hole * sqrt(2) + 2.4` when `mount_hole_diameter > 0`, else `> 0.0` | Extrusion height along `+Z`; `50 × 0.20 mm` layers (DfAM M2 / C4); enforces `>= 1.20 mm` ligament above 45° teardrop apex (`> C3 wall 2e = 0.90 mm`) |
| `wall_thickness` | `1.35 mm` (`= 3e`) | `>= 0.90` geometric construction floor; `>= 1.35 mm` (`3e`) recommended FDM default | Compliant C-clip arm thickness; integer multiple of `e = 0.45 mm` (M1), passes `dfam_check` C3 with margin (`min wall = 1.3496 mm >= 0.90 mm`) and yields PLA strain `1.42% < 1.5%` (S2) |
| `flange_thickness` | `2.70 mm` (`= 6e`) | `>= 1.35` (`>= 3e`) | Mounting base thickness along `+Y` (`Y ∈ [0, 2.70]`); integer multiple of `e = 0.45 mm` (M1); stiff screw seating |
| `flange_length` | `9.0 mm` | `>= d_hole + 2.4` when `mount_hole_diameter > 0`, else `> 0.0` | Mounting ear projection beyond `r_outer` along `±X`; guarantees `>= 1.20 mm` radial land (`> 2e = 0.90 mm`) and clears M3 SHCS head (`r_head = 2.75 mm`) + washer (`r = 3.50 mm`) from saddle (`ear_x - r_outer = 4.50 mm`) |
| `mount_hole_diameter` | `3.0 mm` | `>= 0.0` (`0.0` omits holes) | Nominal M3 screw (`d_hole = 3.30 mm >= C3b 3n = 1.20 mm`) |
| `opening_ratio` | `0.88` | `0.75 <= opening_ratio <= 0.94` AND `2 * opening_ratio * r_inner < cable_diameter` | Ratio of narrowest snap-in throat width to `2 * r_inner`; guarantees positive retention (`W_throat = 5.544 mm < 6.00 mm`, `δ = 0.228 mm/arm`; small cables near `2.0 mm` require `opening_ratio < 0.8696` on `fdm_standard`) |
| `profile` | `None` (`ProfileSpec`) | `ToleranceProfile \| str \| None` | Stored as `self._profile`; resolved via `resolve_profile(self._profile)` in `_build()` and two-tier `resolve_profile(self._profile if profile is None else profile)` in `to_cutter()` |
| `r_inner` (derived) | `cable_diameter / 2 + prof.free.radial` | `3.15 mm` at defaults (`fdm_standard`: `prof.free.radial = 0.15 mm`) | Seated bore `ID = 6.30 mm > 6.00 mm` cable OD (`+0.30 mm` free clearance, C6) |
| `r_outer` (derived) | `r_inner + wall_thickness` | `4.50 mm` (`= 10e`) at defaults | Outer saddle cylinder radius (`r_mid = 3.825 mm`) |
| `stem_width` (derived) | `max(1.35, min(2.70, 1.2 * r_inner))` | `2.70 mm` (`= 6e`) at defaults | Raised central neck joining flange to saddle underside (`±1.35 mm`, midline `φ_stem = 20.67°` / outer-circle `17.46°` from `-Y`, zero tangent cusp at `(0, 0)`) |
| `stem_height` (derived) | `1.80 mm` (`= 4e`) | Clear gap between flange front `Y = flange_thickness` and saddle outer bottom | Vertical stem wall `h_wall = 2.008 mm`; `y_center = flange_thickness + stem_height + r_outer = 9.00 mm`; upper-fillet tangency shifts free curved root to `~24.0°` |
| S3 stem fillets (derived) | `r_fillet = min(0.80, 0.45 * stem_height)` | `0.80 mm` at defaults (`2 * r_fillet = 1.60 < h_wall = 2.008 mm`, leaving `0.656 mm` straight stem wall) | Re-entrant stress-relief fillets at both stem-to-flange and stem-to-saddle corners (DfAM S3, extruded along `+Z`, zero overhang) |
| Full-round arm tips (derived) | Semicircular cap of radius `r_tip = wall_thickness / 2` centered on `r_mid` at angle `±φ_tip` from `+Y` | `sin(φ_tip) = (opening_ratio * r_inner + r_tip) / r_mid` (`φ_tip = 64.31°` at defaults; `y_max = 11.33 mm`) | Exact G1-tangent to inner & outer circles; eliminates acute `< 2e` wedge tips; upper semicircle acts as natural lead-in ramp |
| Peak PLA bending strain (verified) | Castigliano curved-beam integral + Winkler factor `K_i = 1.133` (accounting for upper-fillet root shift `~24.0°`) | `ε_inner = 1.42% < 1.5%` PLA elastic limit (with `r_fillet = 0.80 mm`) | Satisfies DfAM S2 in default PLA without material change |
| `d_hole` (derived) | `mount_hole_diameter + 2.0 * prof.free.radial` | `3.30 mm` at defaults (`fdm_standard`) | Free-fit diametral screw clearance (`+0.30 mm`); used in both ear teardrop bores and `to_cutter()` |
| `ear_x` (derived) | `r_outer + flange_length / 2` | `±9.00 mm` at defaults (`±13.50 mm` total X half-span, `27.0 mm` total X) | Outer ear radial land `2.85 mm > 2e = 0.90 mm`; M3 SHCS head inner edge `6.25 mm` clears `r_outer = 4.50 mm` by `1.75 mm` |
| Teardrop apex (derived) | `45.0°` roof on horizontal ear bores along `Y` | Center `Z = width / 2 = 5.00 mm`; apex `Z = 7.333 mm` (`2.67 mm` top & `3.35 mm` bottom ligament) | Eliminates horizontal bore ceiling overhangs (DfAM OH5 / C1 `nz = -0.7071 > -0.7072`; C3 `>= 0.90 mm`) |
| B1 bed-face chamfer (derived) | `min(0.20, max(0.0, (wall_thickness - 0.90) / 2.0))` × `45°` on `Z = 0` outer/inner perimeter | `0.20 mm` (`= 1h`) at defaults; C-arm bed width `1.35 - 0.40 = 0.95 mm >= 2e = 0.90 mm` | Accepted B1 deviation (`1h` vs `2h–2.5h` to preserve `>= 2e` bed contact width on the `1.35 mm` C-arms); passes C1 (`45°`), C3 (`>= 0.90 mm`), and C4 (`1h` aligned) |
| `_THROUGH_OVERCUT` | `100.0 mm` (half-length along `±Y`) | Total cutter span `200.0 mm` | Matches repository-wide through-hole cutter overcut convention in `to_cutter()` |

---

## Special Considerations

1. **OCCT immutability & self-aliasing guard**: OCCT's `BRepBuilderAPI_Transform(..., copy=False)` can mutate shared `TopLoc_Location` handles in place, and OCCT booleans (`BRepAlgoAPI_Fuse` / `Cut` / `Common`) exhibit undefined behavior when both arguments alias the same underlying `TopoDS_Shape` TShape pointer. `Solid` therefore always passes `copy=True` to `BRepBuilderAPI_Transform` and deep-copies `other._shape` via `BRepBuilderAPI_Copy` whenever `self._shape.IsSame(other._shape)`.
2. **Upstream PyPI `cadquery-ocp` vs `cadquery-ocp-novtk` wheel split**:
   - Empirically verified against PyPI metadata: `cadquery==2.8.0` depends on `cadquery-ocp<8.0,>=7.9.3.1` (bundles `OCP.IVtk*` + `vtk`), whereas `build123d==0.12.0` depends on `cadquery-ocp-novtk<8.0,>=7.9` (drops `IVtk*` and `vtk`) and `build123d==0.14.0` depends on `cadquery-ocp-novtk<8.1,>=8.0`. Both distributions install into the same `OCP/` site-packages directory, so naive co-installation clobbers `OCP`.
   - Strategy: Separate CI environments (`requirements-ci.txt` for CadQuery + `requirements-ci-build123d.txt` pinning `build123d==0.12.0` for zero-CadQuery `build123d`) plus a multi-target `docker/Dockerfile` (`base` running as `root`, leaf stages `build123d` and default final `cadquery` installing as `root` before switching `USER ${USERNAME}`). Both CI environments share the OCCT 7.9 ABI, ensuring identical HLR SVG output and B-Rep topology. Local contributors who explicitly want both backends in one virtualenv can follow a documented advanced recipe in `README.md` (`pip install cadquery==2.8.0` followed by `pip install --no-deps build123d==0.12.0` + its pure-Python deps), keeping default installs and CI 100% clean.
3. **Optional `vtk` in `render_png.py`**: `cadquery-ocp-novtk` environments do not bundle `vtk`. Every B-Rep, STEP, STL, SVG, DfAM, topology, diff, and section tool works with **zero** `vtk` dependency. `vibe_cading/tools/render_png.py` lazy-imports `vtk` inside its rendering functions and raises an explicit `ImportError` recommending `pip install vtk` (or using SVG previews via `preview.py`) when `vtk` is absent.
4. **Rebase coordination with in-flight `feat/agent-self-verify-tooling`**: The sibling branch `feat/agent-self-verify-tooling` adds `dfam_check.py`, `render_png.py`, `step_primitives.as_shape`/`rotate_xyz`, `model_loader.NAMED_VIEWS`/`load_target_pieces`/`load_target_solid`, and 3 new MCP tools (`inspect_model`, `section_model`, `check_interference`). PR 1 MUST branch from `main` **after** `feat/agent-self-verify-tooling` merges (or rebase cleanly onto it) so all 7 MCP tools and every new CLI tool land on `Solid` with zero CadQuery imports in one pass.
5. **Registration boundaries (`build.toml` and `visual_contracts.toml`)**:
   - `CableClip` is **NOT** added to `build.toml` (requires explicit human confirmation per `vibe/INSTRUCTIONS.md`).
   - `visual_contracts.toml` gains an optional `backend = "cadquery" | "build123d"` field (default `"cadquery"`) and `check_visual_contract_freshness.py` gains `--backend {all,cadquery,build123d}` (coverage gate inspects the full manifest across all backends; both freshness verification and `--update` honor `--backend`). `CableClip`'s visual contract is registered with `backend = "build123d"` and enforced by `test-build123d`, while `build-and-contracts` enforces `--backend cadquery` (42/42).
6. **`CableClip` DfAM-FDM accepted B1 deviation & orientation record**: Lying flat on `Z = 0` extruded along `+Z` puts bending tension in-plane along continuous XY perimeter loops (O1/O3). The bed-face elephant's-foot chamfer is intentionally sized at `0.20 mm × 45°` (`1h`) rather than `2h–2.5h` (`0.4–0.5 mm`) — an explicitly accepted B1 deviation so the `1.35 mm` (`3e`) C-arms retain `0.95 mm >= 2e = 0.90 mm` bed contact width and pass C3 without thinning the first layer.
7. **Instruction-graph changes excluded**: Updating `vibe/INSTRUCTIONS.md`, `vibe/agents/tl.md`, and `vibe/skills/` to document `Solid` and `build123d` authoring rules is explicitly out of scope for these implementation PRs and deferred to a dedicated Admin instruction-graph PR per `vibe/INSTRUCTIONS.md` (*Instruction-Graph Changes*).
8. **No unmeasured wall-time SLAs**: Per `vibe/INSTRUCTIONS.md` §4 (*Entry-Point Full-Execution Probe*), this design brief sets zero unmeasured CI-step or execution-time budgets; performance is evaluated empirically during representative-scale verification runs.

---

## Data & Interface Contracts

> **Domain Integrity Gate = YES.** Every public Python class, protocol, JSON wire schema, CLI/MCP boundary, and static-guard contract is specified normatively below.

### Contract 1 — `vibe_cading.geometry` (`Solid`, `BBox`, `GeometryError`, `import_step`)

#### 1.1 `GeometryError` (`vibe_cading/geometry/solid.py`)
```python
class GeometryError(RuntimeError):
    """Raised when an OCCT geometric operation (boolean, export, tessellation) fails."""
```

#### 1.2 `BBox` (`vibe_cading/geometry/bbox.py`)
Frozen dataclass with `__slots__ = True` (pure Python floats, zero OCCT references):
```python
@dataclass(frozen=True, slots=True)
class BBox:
    xmin: float
    ymin: float
    zmin: float
    xmax: float
    ymax: float
    zmax: float

    @property
    def xlen(self) -> float: ...   # xmax - xmin
    @property
    def ylen(self) -> float: ...   # ymax - ymin
    @property
    def zlen(self) -> float: ...   # zmax - zmin
    @property
    def size(self) -> tuple[float, float, float]: ...    # (xlen, ylen, zlen)
    @property
    def center(self) -> tuple[float, float, float]: ...  # ((xmin+xmax)/2, ...)

    def to_dict(self, *, round_dp: int | None = 4) -> dict[str, float]:
        """Return {'xmin','xmax','ymin','ymax','zmin','zmax','xlen','ylen','zlen'}."""
```
- **Invariant**: Constructed via `BRepBndLib.AddOptimal_s(shape, bnd_box, False)` (exact B-Rep bounds, unaffected by cached triangulation deflection). Calling `Solid.bounding_box()` on an empty solid (`is_empty is True` or `bnd_box.IsVoid()`) raises `ValueError("Cannot compute bounding box of an empty Solid")`.

#### 1.3 `Solid` (`vibe_cading/geometry/solid.py`)
Immutable value object (`__slots__ = ("_shape",)`):
```python
class Solid:
    __slots__ = ("_shape",)

    def __init__(self, shape: Any) -> None:
        """Wrap an OCP TopoDS_Shape. Rejects None or shape.IsNull() with ValueError,
        and non-TopoDS_Shape objects with TypeError. Prefer Solid.from_native() at boundaries."""

    # --- Constructors & Native Interop ---
    @classmethod
    def empty(cls) -> Solid:
        """Return a valid empty Solid backed by an empty TopoDS_Compound."""

    @classmethod
    def compound(cls, items: Iterable[Solid]) -> Solid:
        """Combine 1+ Solid instances into a multi-body TopoDS_Compound without boolean union.
        Flattens empty items; raises ValueError if iterable is empty or all items are empty;
        raises TypeError if any element is not a Solid."""

    @classmethod
    def from_native(cls, obj: Any) -> Solid:
        """Zero-copy wrap of Solid (idempotent), TopoDS_Shape, cq.Workplane, cq.Shape,
        build123d.Shape / BuildPart / ShapeList, or any duck-typed object exposing
        .wrapped: TopoDS_Shape.
        Raises ValueError on empty cq.Workplane / empty ShapeList / null TopoDS_Shape.
        Raises TypeError on unsupported types.
        NEVER imports cadquery or build123d (checks sys.modules first)."""

    def to_ocp(self) -> Any:
        """Return the underlying OCP.TopoDS.TopoDS_Shape (zero-copy)."""

    def to_cadquery(self) -> Any:
        """Return a cadquery.Workplane wrapping self._shape (zero-copy, lazy import).
        Raises ImportError with install guidance if cadquery is not installed."""

    def to_build123d(self) -> Any:
        """Return a build123d.Shape wrapping self._shape (zero-copy, lazy import).
        Raises ImportError with install guidance if build123d is not installed."""

    # --- Rigid Transforms (always copy=True, return new Solid) ---
    def translate(self, vec: tuple[float, float, float]) -> Solid:
        """Translate by (dx, dy, dz) in mm. Raises ValueError if len(vec) != 3."""

    def rotate(
        self,
        axis: Literal["X", "Y", "Z"] | tuple[float, float, float],
        angle_deg: float,
        origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> Solid:
        """Right-hand-rule rotation by angle_deg (degrees, CCW looking from +axis toward origin).
        Raises ValueError on unknown axis string or zero-length axis vector."""

    def mirror(
        self,
        plane: Literal["XY", "YX", "XZ", "ZX", "YZ", "ZY"] | tuple[float, float, float] = "XY",
        origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> Solid:
        """Mirror across the named coordinate plane or plane defined by normal vector at origin.
        Raises ValueError on unknown plane string or zero-length normal vector."""

    # --- Booleans (no operator overloads; self-aliasing safe) ---
    def union(self, other: Solid) -> Solid: ...
    def cut(self, other: Solid) -> Solid: ...
    def intersect(self, other: Solid) -> Solid: ...

    # --- Inspection ---
    @property
    def is_empty(self) -> bool:
        """True iff the underlying shape has zero non-compound sub-shapes
        (TopAbs_SOLID / SHELL / FACE / WIRE / EDGE / VERTEX), including nested empty compounds."""

    @property
    def solid_count(self) -> int:
        """Count of unique TopAbs_SOLID sub-shapes (via TopTools_IndexedMapOfShape)."""

    def solids(self) -> tuple[Solid, ...]:
        """Tuple of individual single-body Solid wrappers for each unique TopAbs_SOLID."""

    @property
    def volume(self) -> float:
        """Total volume in mm^3 via BRepGProp.VolumeProperties_s (0.0 if is_empty)."""

    @property
    def area(self) -> float:
        """Total surface area in mm^2 via BRepGProp.SurfaceProperties_s (0.0 if is_empty)."""

    @property
    def center_of_mass(self) -> tuple[float, float, float]:
        """Center of mass (x, y, z) in mm. Raises ValueError if is_empty or volume == 0."""

    def bounding_box(self) -> BBox:
        """Exact B-Rep bounding box via BRepBndLib.AddOptimal_s."""

    # --- Tessellation & Export ---
    def tessellate(
        self,
        tolerance: float = 0.03,
        angular_tolerance: float = 0.1,
    ) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
        """Run BRepMesh_IncrementalMesh(shape, tolerance, True, angular_tolerance, True)
        (isRelative=True matching CadQuery Shape.mesh(), parallel=True, applying face
        TopLoc_Location transformations to mesh nodes) and extract outward-wound triangles
        (reversing winding on TopAbs_REVERSED faces). Delegates to internal helper
        _tessellate_occ_shape(occ_shape, tolerance, angular_tolerance) so pure-OCP
        tools (dfam_check.py) can tessellate single TopoDS_Face handles directly.
        Returns (vertices, triangles) with 0-based indices; empty ([], []) if is_empty.
        Verify mesh-density parity via tests/tools/test_surface_diff.py and
        tests/tools/test_dfam_check.py (note: reference_contracts.toml has 0 active rows)."""

    def export_step(self, path: str | Path) -> Path:
        """Set BOTH Interface_Static.SetCVal_s('xstep.cascade.unit', 'MM') and
        Interface_Static.SetCVal_s('write.step.unit', 'MM') (matching CadQuery 2.8.0
        shapes.py:553-556) and write AP214 STEP via STEPControl_Writer (creates parent dirs).
        Returns Path. Raises ValueError if is_empty; GeometryError if OCCT write status != IFSelect_RetDone."""

    def export_stl(
        self,
        path: str | Path,
        *,
        tolerance: float = 0.03,
        angular_tolerance: float = 0.1,
        ascii: bool = False,
    ) -> Path:
        """Mesh via BRepMesh_IncrementalMesh and write STL via StlAPI_Writer
        (setting property writer.ASCIIMode = ascii; OCP 7.9 exposes ASCIIMode as a property).
        Returns Path. Raises ValueError if is_empty; GeometryError on write failure."""

    def to_svg(
        self,
        projection_dir: tuple[float, float, float] | str = "iso_ne",
        *,
        show_hidden: bool = True,
        fix_viewport: bool = True,
        round_dp: int | None = 3,
        width: float = 400.0,
        height: float = 400.0,
        stroke_width: float = 0.25,
    ) -> str:
        """Render canonical HLR SVG string via vibe_cading.geometry.svg.render_svg."""

    def export_svg(
        self,
        path: str | Path,
        projection_dir: tuple[float, float, float] | str = "iso_ne",
        *,
        show_hidden: bool = True,
        fix_viewport: bool = True,
        round_dp: int | None = 3,
        width: float = 400.0,
        height: float = 400.0,
        stroke_width: float = 0.25,
    ) -> Path:
        """Write canonical HLR SVG to path (UTF-8, creates parent dirs). Returns Path."""
```

- **Empty-solid boolean identity rules**:
  - `a.union(b)`: if `a.is_empty` return `b`; if `b.is_empty` return `a`.
  - `a.cut(b)`: if `a.is_empty` or `b.is_empty` return `a`.
  - `a.intersect(b)`: if `a.is_empty` or `b.is_empty` return `Solid.empty()`.
  - Non-`Solid` `other` always raises `TypeError` (never silently accepts `cq.Workplane`).
  - When OCCT boolean `op.IsDone()` is `False`, raise `GeometryError` with operation name and OCCT status message. If a valid `cut` or `intersect` eliminates all material (resulting shape has zero non-compound sub-shapes), return `Solid.empty()`.

#### 1.4 `import_step` (`vibe_cading/geometry/io.py`)
```python
def import_step(path: str | Path) -> Solid:
    """Set Interface_Static.SetCVal_s('xstep.cascade.unit', 'MM') and import a STEP
    (.step/.stp) file via pure-OCP STEPControl_Reader, calling reader.TransferRoots()
    and wrapping reader.OneShape() (preserving multi-root STEP assemblies).
    Raises FileNotFoundError if path does not exist.
    Raises GeometryError if IFSelect_RetDone fails, TransferRoots transfers 0 shapes,
    or OneShape() is null or yields Solid.is_empty == True."""
```

#### 1.5 `Solid.from_native` Dispatch Contract (`vibe_cading/geometry/_interop.py`)
Strict evaluation order (guarantees zero unintended backend imports):
1. `isinstance(obj, Solid)` → return `obj` immediately (idempotent, zero imports).
2. Check `"cadquery" in sys.modules`: if present and `isinstance(obj, cq.Workplane)`: extract `vals = obj.vals()`; if empty raise `ValueError("Cannot wrap empty cadquery.Workplane; use Solid.empty() explicitly")`; if `len(vals) == 1` extract `vals[0].wrapped`; else pack into a `TopoDS_Compound` via `BRep_Builder().MakeCompound`.
3. Check `"build123d" in sys.modules`: if present:
   - `isinstance(obj, bd.BuildPart)` → unwrap `obj.part.wrapped` (raise `ValueError` if `obj.part is None`).
   - `isinstance(obj, bd.ShapeList)` → pack non-null elements into `TopoDS_Compound` (raise `ValueError` if empty).
   - `isinstance(obj, bd.Shape)` → unwrap `obj.wrapped`.
4. Duck-typed `.wrapped` check (`hasattr(obj, "wrapped")`): extract `obj.wrapped`, verify `isinstance(shape, TopoDS_Shape)` and `not shape.IsNull()`.
5. Raw `TopoDS_Shape` check (`isinstance(obj, TopoDS_Shape)`): verify `not obj.IsNull()`.
6. Otherwise raise `TypeError(f"Cannot convert {type(obj).__qualname__} to Solid")`.

---

### Contract 2 — Canonical Pure-OCP HLR SVG Renderer (`vibe_cading/geometry/svg.py`)

- **Zero top-level OCCT/CadQuery/build123d imports**: `NAMED_VIEWS` and `DEFAULT_VIEWS` are pure stdlib constants at module top, re-exported by `vibe_cading/geometry/__init__.py` and `vibe_cading/tools/model_loader.py` (single source of truth).
- **Public functions**:
  ```python
  NAMED_VIEWS: dict[str, tuple[float, float, float]]  # 14 canonical directions (matching model_loader.py)
  DEFAULT_VIEWS: list[str] = ["top", "front", "left"]

  def fix_svg_viewport(svg_text: str, *, pad: float = 10.0) -> str: ...
  def round_svg_coords(svg_text: str, *, dp: int = 3) -> str: ...

  def render_svg(
      solid: Solid,
      projection_dir: tuple[float, float, float] | str = "iso_ne",
      *,
      show_hidden: bool = True,
      fix_viewport: bool = True,
      round_dp: int | None = 3,
      width: float = 400.0,
      height: float = 400.0,
      margin_left: float = 200.0,
      margin_top: float = 20.0,
      stroke_width: float = 0.25,
      stroke_color: tuple[int, int, int] = (0, 0, 0),
      hidden_color: tuple[int, int, int] = (160, 160, 160),
      show_axes: bool = False,
      focus: float | None = None,
  ) -> str: ...

  def export_svg(solid: Solid, path: str | Path, ...) -> Path: ...
  ```
- **Byte-identity invariants** (matching installed CadQuery 2.8.0 `cadquery/occ_impl/exporters/svg.py` verbatim):
  - Constants: `CURVE_3D_TOLERANCE = 1e-6`, `DISCRETIZATION_TOLERANCE = 1e-3`, `BB_SCALE = 0.75`, `VIEWPORT_PAD = 10`.
  - Edge traversal: `TopTools_IndexedMapOfShape` + `TopExp.MapShapes_s(compound, TopAbs_EDGE, edge_map)` (1-indexed `1..edge_map.Extent()`), filtering out `BRep_Tool.Degenerated_s(edge)`.
  - Bounds: `BRepBndLib.AddOptimal_s` over a single `TopoDS_Compound` combining `hidden + visible` shapes.
  - Stroke width & hidden dasharray: if `stroke_width == -1.0`, compute `stroke_width = 1.0 / unitScale`; otherwise preserve `stroke_width` verbatim (`0.25` by default). Emit `stroke-dasharray="{stroke_width},{stroke_width}"` on the hidden-lines `<g>` tag (producing `stroke-dasharray="0.25,0.25"` for default `0.25`), along with exact CadQuery 2.8.0 `unitScale`, `xTranslate`, `yTranslate`, SVG header/group indentation, and attribute spacing.
  - Pipeline order: generate full-precision SVG → apply `fix_svg_viewport` on full-precision `d` coordinates (`pad = 10`) → apply `round_svg_coords(text, dp=round_dp)` on `d="..."` tokens only.
  - **Path-mutating compatibility wrappers**: `vibe_cading/tools/preview.py` retains thin `_fix_svg_viewport(svg_path: Path) -> None` and `_round_svg_coords(svg_path: Path) -> None` wrappers (reading UTF-8, calling `fix_svg_viewport` / `round_svg_coords`, writing UTF-8) for existing unit tests, while `vibe_cading/tools/step_preview.py` migrates directly to `load_step(step_path).solid.export_svg(...)`.
  - **Errors**: `ValueError` if `solid.is_empty`, unknown view name string, zero-length `projection_dir`, or projected bounding box is void / zero-span in both X and Y.

---

### Contract 3 — Unified Backend-Neutral Protocols (`vibe_cading/protocols.py` & Domain Modules)

All modules below have **zero `cadquery` and zero `OCP` imports** (`Solid` and `ProfileSpec` imported under `if TYPE_CHECKING:`). Every family signature preserves the **exact live codebase signatures**, changing only geometry types to `Solid` and profile annotations to `ProfileSpec`:

```python
# vibe_cading/protocols.py
ColorSpec = str | tuple[float, float, float]
AssemblyPiece = tuple["Solid", str, ColorSpec]

@runtime_checkable
class PartProtocol(Protocol):
    @property
    def solid(self) -> Solid: ...

@runtime_checkable
class CutterProtocol(Protocol):
    def to_cutter(self, profile: ProfileSpec = None) -> Solid: ...

@runtime_checkable
class ScrewProtocol(PartProtocol, CutterProtocol, Protocol):
    @property
    def solid(self) -> Solid: ...
    def to_cutter(
        self,
        profile: ProfileSpec = None,
        fit: str = "clearance",
    ) -> Solid: ...

@runtime_checkable
class NutProtocol(PartProtocol, CutterProtocol, Protocol):
    @property
    def solid(self) -> Solid: ...
    def to_cutter(self, profile: ProfileSpec = None) -> Solid: ...

@runtime_checkable
class JointProtocol(CutterProtocol, Protocol):
    def male(self, overlap: float = 1.0) -> Solid: ...
    def to_cutter(self, profile: ProfileSpec = None) -> Solid: ...

@runtime_checkable
class FastenerDriveProtocol(CutterProtocol, Protocol):
    def to_cutter(self, profile: ProfileSpec = None) -> Solid: ...

FastenerDrive = FastenerDriveProtocol  # canonical alias re-exported by screws/drives.py
```

- **Backwards-compatible re-export map** (zero `cadquery` imports in all 4 files; paired with PEP 562 lazy `__getattr__` in `mechanical/{screws,nuts,joints}/__init__.py` so importing any re-export never drags `cadquery` into `sys.modules`):
  - `vibe_cading/mechanical/protocols.py` → `PartProtocol`, `CutterProtocol`
  - `vibe_cading/mechanical/screws/protocol.py` → `ScrewProtocol`
  - `vibe_cading/mechanical/nuts/protocol.py` → `NutProtocol`
  - `vibe_cading/mechanical/joints/protocol.py` → `JointProtocol`
- **Domain protocols**:
  - `vibe_cading/rc/wheels/faces/protocol.py`: `WheelFace.build_web_solid(self, outer_overlap: float = 0.6, rear_gusset: Solid | None = None) -> Solid` (paired with PEP 562 lazy `rc/wheels/__init__.py` and `rc/wheels/faces/__init__.py`).
  - `vibe_cading/rc/wheels/hub_interfaces.py`:
    - `HubInterfaceSpec(Protocol)`: the 14 pure-data dimensional attributes + 5 pure-math methods (`bolt_positions`, `bolt_clearance_diameter`, `bolt_head_dims`, `bolt_tap_diameter`, `check_hex_clearance`) accepting `profile: ProfileSpec = None`.
    - `HubInterface(HubInterfaceSpec, Protocol)`: preserves exact live geometry-builder signatures from `hub_interfaces.py:144-164` on `Solid`:
      - `build_hub_body(self, thickness: float) -> Solid`
      - `build_hub_interlock(self, overlap: float = 0.5) -> Solid`
      - `build_barrel_pocket_cutter(self, profile: ProfileSpec = None) -> Solid`
      - `build_barrel_boss_ring(self, web_thickness: float, profile: ProfileSpec = None) -> Solid`
    - Helper functions preserve exact live parameter names (`hub_interfaces.py:459-498`) and lazy-import `ClearanceHole`/`CounterboreHole` inside the function body:
      - `cut_bolt_clearance_circle(part: Solid, hub_interface: HubInterfaceSpec, depth: float, profile: ProfileSpec = None) -> Solid`
      - `cut_bolt_counterbore_circle(part: Solid, hub_interface: HubInterfaceSpec, entry_z: float, shaft_depth: float, profile: ProfileSpec = None) -> Solid`
    - Imports `METRIC_SIZES` and `IMPERIAL_SIZES` from kernel-free `vibe_cading/mechanical/screws/constants.py` so importing `vibe_cading.rc.wheels.hub_interfaces` pulls zero `cadquery` or `OCP`.
  - `vibe_cading/mechanical/gears/base.py`: `Gear(ABC)` — pure-math classmethods, abstract `@property def solid(self) -> Solid`, pure-OCP `bore_cutter(...) -> Solid`, backend-agnostic `mesh_with(...) -> tuple[Solid, Solid]`. Zero `cadquery` imports anywhere in `base.py` (paired with PEP 562 lazy `mechanical/gears/__init__.py`).
  - `vibe_cading/mechanical/bearings.py`: `Bearing` implements `PartProtocol` (`.solid -> Solid`); documented multi-cutter API (`outer_pocket(self, profile: ProfileSpec = None, fit: _FitGradeName = "press") -> Solid`, `shaft_cutter(self, profile: ProfileSpec = None) -> Solid`, plus `blind_pocket_dims(..., profile: ProfileSpec = None, ...)`) outside single-cutter `CutterProtocol`.

---

### Contract 4 — Centralized Tolerance Resolution (`vibe_cading/print_settings.py`)

```python
ProfileSpec = Union[ToleranceProfile, str, None]

def resolve_profile(profile: ProfileSpec = None) -> ToleranceProfile:
    """Resolve a profile argument to a ToleranceProfile.
    - ToleranceProfile -> returned as-is
    - str -> get_profile(profile)
    - None -> get_profile()  (active PRINT_PROFILE env var or 'fdm_standard')
    - anything else -> raises TypeError
    """
```

- **Two-tier precedence & `.tolerance` invariant (`vibe_cading/mechanical/holes.py` & `CableClip`)**: All 7 hole classes store constructor `self._profile: ProfileSpec = profile` (defaulting to `None`), update all 7 `@property def tolerance(self) -> ToleranceProfile` properties to return `resolve_profile(self._profile)` (preventing `AttributeError: 'NoneType'` on `.solid`), and resolve call-time precedence via `resolve_profile(self._profile if profile is None else profile)` inside `.to_cutter(profile=None)`. `CableClip.to_cutter(profile=None)` follows the exact same two-tier precedence (`resolve_profile(self._profile if profile is None else profile)`). Call-time `profile` overrides constructor `self._profile`, which overrides global `PRINT_PROFILE` / `"fdm_standard"`.
- **Complete consolidation sweep**: Replace every local `_resolve_profile`, inline `isinstance(profile, str)`, `profile or get_profile()`, and raw `get_profile(profile)` call across:
  - `mechanical/holes.py`, `mechanical/hinge.py`, `mechanical/nuts/{metric,tnut}.py` (including `TNut.to_captive_slot`), `mechanical/screws/*.py`, `mechanical/joints/*.py`, `mechanical/magnets.py`, `mechanical/bearings.py` (including `blind_pocket_dims`), `mechanical/inserts.py`, `mechanical/standoffs.py`, `mechanical/enclosures/pcb_standoff.py`
  - `lego/block.py`, `lego/axle_cross_hole_gauge.py`, `lego/technic_l_liftarm.py`, `lego/cutters/{technic_pin_hole,technic_axle_hole}.py`
  - `lego_adapters/servos/shaft.py`, `lego_adapters/technic_pin_hole_bushing.py`, `lego_adapters/poweredup_hub/{battery_tray,battery_tray_cap,cover,housing,latch_geometry}.py`, `lego_adapters/axle_hex_hub/{compression_collet,hex_insert_hub}.py`
  - `rc/wheels/hub_interfaces.py`, `rc/arrma_granite_wing_spacer.py`, `rc/freespin_hex_hub.py`, `rc/arrma_223s_esc_mount.py`, `rc/hex_hub_bearing/{bearing_hex_housing,hex_hub_nut}.py`, `parts/arrma_vorteks_223s/motor_mount_plate.py`
- **Default `profile: ProfileSpec = None` invariant & material-pinned RC carve-outs**: Every reusable library cutter method and tolerance-taking constructor defaults to `profile: ProfileSpec = None` so `PRINT_PROFILE` is respected uniformly. **Explicit carve-out for material-pinned application parts**: `Arrma223sEscMount(material: ProfileSpec = "petg")` (`vibe_cading/rc/arrma_223s_esc_mount.py`, heat-adjacent ESC mount) and `MotorMountPlate(material: ProfileSpec = "PLA")` (`parts/arrma_vorteks_223s/motor_mount_plate.py`) route through `resolve_profile(material)` (accepting `ToleranceProfile | str | None`) while preserving their deliberate `material` parameter names and material-specific defaults (protecting `build.toml` and committed `visual_contracts/2026-08-31-arrma-223s-receiver-mount_design_iso_ne.svg`).

---

### Contract 5 — `engine_api.json` Schema `1.2` (`vibe_cading/tools/engine_api/extractor.py`, `gen_engine_api.py`, `validate_engine_api.py`)

- **Version constant**: `SCHEMA_VERSION = "1.2"` in `vibe_cading/tools/engine_api/extractor.py`, imported by `validate_engine_api.py` (lockstep).
- **Exact wire JSON shape** (strictly additive to live `gen_engine_api.py:75-78` and `ClassRecord.to_dict()` at `extractor.py:170-178` — adding ONLY `"capabilities"`):
  ```json
  {
    "schema_version": "1.2",
    "classes": [
      {
        "module": "vibe_cading.mechanical.screws.metric",
        "name": "MetricMachineScrew",
        "fqn": "vibe_cading.mechanical.screws.metric.MetricMachineScrew",
        "doc": "...",
        "constructors": [...],
        "result_accessor": ".solid",
        "capabilities": ["solid", "cutter"]
      }
    ]
  }
  ```
- **Closed capability taxonomy & intra-repo cross-module AST inheritance** (always sorted in canonical order `["solid", "cutter", "male"]`):
  - `"solid"` iff the class or any resolved intra-repo ancestor defines `@property def solid` OR assigns `self.solid = ...` inside `__init__`. (In addition, `T10` converts `parts/arrma_vorteks_223s/motor_mount_plate.py` to `@property def solid -> Solid` so all shipped parts follow one uniform idiom.)
  - `"cutter"` iff the class or any resolved intra-repo ancestor defines `def to_cutter(...)`.
  - `"male"` iff the class or any resolved intra-repo ancestor defines `def male(...)`.
  - **Cross-module AST resolution (pure stdlib, zero runtime imports)**: `extract_classes()` builds an in-memory map `{fqn: (class_node, module_import_map)}` across all parsed ASTs before computing `capabilities`, walking resolved base-class chains across files. This accurately resolves `HelicalGear(SpurGear)` (`vibe_cading/mechanical/gears/helical.py` → `spur.py`) to `capabilities: ["solid"], result_accessor: ".solid"`, `MetricNylocNut(MetricHexNut)` to `["solid", "cutter"]`, and all future cross-file subclasses.
- **`result_accessor` derivation invariant** (enforced by both `extractor.py` and `validate_engine_api.py`):
  - `"solid"` in `capabilities` ⇔ `result_accessor == ".solid"` (note: `DovetailJoint` and `CantileverSnapFit` define `@property def solid`, `to_cutter`, and `male`, yielding `capabilities: ["solid", "cutter", "male"]`, `result_accessor: ".solid"`)
  - `"solid"` not in `capabilities` and `"cutter"` in `capabilities` ⇔ `result_accessor == ".to_cutter()"` (fixes `HexDrive`, `SlottedDrive`, `PhillipsDrive`, `TorxDrive`, `HeatSetInsert`)
  - `"solid"` not in `capabilities` and `"cutter"` not in `capabilities` and `"male"` in `capabilities` ⇔ `result_accessor == ".male()"`
  - `capabilities == []` ⇔ `result_accessor is None`
- **Subtree exclusions**: `gen_engine_api.py` passes `exclude=[repo_root / "vibe_cading" / "mcp", repo_root / "vibe_cading" / "geometry"]` (mirrored in `tests/tools/test_engine_api_allowed_values.py`'s `records` fixture). `validate_engine_api.py` adds a hard error if any FQN begins with `vibe_cading.geometry.` or `vibe_cading.mcp.`.
- **Pure-stdlib import invariant**: `extractor.py` keeps strictly `{"ast", "sys", "collections", "dataclasses", "pathlib"}` (no new imports).
- **MCP contract compatibility**: `vibe_cading/mcp/contract.py` stays `TOOL_CONTRACT_VERSION = "1.1"`; `query_engine_class` returns the full `ClassRecord` verbatim (exposing `"capabilities"` and accurate `"result_accessor"`) and echoes `"engine_api_schema_version": "1.2"`.

---

### Contract 6 — Backend-Isolation Guard (`vibe_cading/tools/check_backend_isolation.py`)

Invoked as a mandatory check in CI `lint` job (`python3 vibe_cading/tools/check_backend_isolation.py`), **staged in exact lockstep with PR 1–3 migrations** so every PR's own CI stays green:

- **Layer A (AST static check)**: Parses every scanned Python file and fails (exit code 1, printing `file:line: forbidden import <mod>`) if ANY `import cadquery`, `from cadquery ...`, `import build123d`, or `from build123d ...` AST node (`Import` / `ImportFrom`) appears anywhere (module-level OR function-local):
  - **PR 1 scanned set**:
    - `vibe_cading/__init__.py`
    - `vibe_cading/protocols.py`
    - `vibe_cading/print_settings.py`
    - `vibe_cading/geometry/*.py` — **sole allowlist**: `vibe_cading/geometry/_interop.py` MAY contain function-local lazy `cadquery`/`build123d` imports inside `to_cadquery()` / `to_build123d()` (top-level imports in `_interop.py` remain forbidden!)
    - `vibe_cading/mechanical/protocols.py`, `vibe_cading/mechanical/screws/protocol.py`, `vibe_cading/mechanical/nuts/protocol.py`, `vibe_cading/mechanical/joints/protocol.py`
    - `vibe_cading/tools/**/*.py` (all CLI tools, `engine_api/`, checkers)
    - `vibe_cading/mcp/**/*.py` (all MCP modules)
    - `build.py`
  - **PR 2 additions**:
    - `vibe_cading/mechanical/screws/constants.py`
    - `vibe_cading/mechanical/gears/base.py`
    - `vibe_cading/rc/wheels/faces/protocol.py`
- **Layer B (Runtime clean-subprocess `sys.modules` check)**: Spawns a clean `python3 -c` subprocess importing the target modules and asserts **no** key in `sys.modules` starts with `"cadquery"`, `"build123d"`, or `"OCP"`:
  - **PR 1 import set**: `vibe_cading`, `vibe_cading.geometry`, `vibe_cading.protocols`, `vibe_cading.print_settings`, `vibe_cading.mechanical.protocols`, `vibe_cading.mechanical.screws.protocol`, `vibe_cading.mechanical.nuts.protocol`, `vibe_cading.mechanical.joints.protocol`, `vibe_cading.tools.model_loader`, `vibe_cading.tools.preview`, `vibe_cading.tools.dfam_check`, `vibe_cading.tools.render_png`, `vibe_cading.tools.step_primitives`, `vibe_cading.mcp.tools`.
  - **PR 2 additions**: `vibe_cading.mechanical.screws.constants`, `vibe_cading.mechanical.gears.base`, `vibe_cading.rc.wheels.hub_interfaces`, `vibe_cading.rc.wheels.faces.protocol` (enabled by PEP 562 lazy `gears`/`wheels`/`faces` `__init__.py` + `screws/constants.py`).
  - **PR 3 addition**: `vibe_cading.mechanical.enclosures.cable_clip` (enabled by PEP 562 lazy `enclosures/__init__.py` + lazy `build123d` inside `CableClip._build`/`to_cutter`).

---

### Contract 7 — CLI Tools, `build.py`, `mcp/tools.py`, & Packaging/CI/Docker Matrix

| Component | Post-migration contract |
|---|---|
| `vibe_cading/tools/step_primitives.py` | `LoadedStep(solid: Solid, occ_compound: Any)` stays a **`NamedTuple`** (not `@dataclass`, preserving PR 1 zero-diff on `engine_api.json`); `load_step(path) -> LoadedStep` (delegates to `import_step`, wraps failures in `StepLoadError(OSError)`); `as_solid(obj, label="shape") -> Solid` (delegates to `Solid.from_native`; `as_shape` retained as thin alias to `as_solid` for external scripts); `rotate_xyz(solid: Solid, angles_deg) -> Solid`; `vec3`, `face_area` (lazy `OCP` imports). Zero `cadquery` imports. |
| `vibe_cading/tools/model_loader.py` | Re-exports `NAMED_VIEWS` from `vibe_cading.geometry.svg`; preserves exact live signature `resolve_solid(instance, *, missing: str = "raise") -> Solid \| Any \| None` and all three `missing` modes (`"none"` → `None`, `"instance"` → `instance` when `.solid` absent, `"raise"` → **`ValueError`** — matching live `model_loader.py:242, 255-258` and `mcp/tools.py:502`); when `.solid` IS present, Phase 1 wraps legacy `cq.Workplane` via `Solid.from_native` and Phase 2 enforces strict `isinstance(val, Solid)` raising `TypeError` on unwrapped native handles. `load_assembly` normalizes pieces via `Solid.from_native` in PR 1 (strict `isinstance(..., Solid)` in PR 2). `pieces_to_solid(pieces: list[AssemblyPiece]) -> Solid`, `load_target_pieces`, `explode_pieces`, `load_target_solid` operate on `Solid`. |
| `vibe_cading/tools/preview.py` & `step_preview.py` | Pure-OCP rendering via `solid.export_svg(...)`; `_annotate_svg` uses `solid.bounding_box()`. Retains thin `Path`-mutating compatibility wrappers `_fix_svg_viewport(svg_path: Path) -> None` and `_round_svg_coords(svg_path: Path) -> None` (delegating to string-level helpers in `vibe_cading.geometry.svg`) plus `NAMED_VIEWS` / `DEFAULT_VIEWS` re-exports. `step_preview.py` calls `load_step(step_path).solid.export_svg(...)` directly (harmonizing 3-dp rounding with `preview.py`). Zero `cadquery` imports. |
| `vibe_cading/tools/view.py` | Calls `ocp_vscode.show(*[s.to_ocp() for s in solids], names=..., colors=...)` (smoke-tested inside Docker against `ocp_vscode` on single solids and multi-body `TopoDS_Compound` `PrintInPlaceHinge` / `RcWheel` in PR 1 `T6`); `--export` writes `Solid.compound(solids).export_step(export)` (multi-body STEP compound, never boolean union). PR 1 normalizes `view_demo`, `view_assembly`, and `view_single`/`view_multiple` (`missing="instance"`) via `Solid.from_native(...)` until PR 2 switches to strict `Solid`. Zero `cadquery` imports. |
| `vibe_cading/tools/dfam_check.py` | Pure OCP + `Solid` across all 7 checks (`topology`, `c1`, `c2`, `c3`, `c3b`, `c4`, `c5`); `exact_bbox(solid)` delegates to `as_solid(obj).bounding_box()`; `_orient_with_shift` uses `rotate_xyz` + `solid.translate(...)`; pure-OCP face normals use `BRepGProp_Face(face).Normal(u, v, p, vn)` (handles `TopAbs_REVERSED` natively, matching `cq.Face.normalAt()` and `hole_finder.py:101`); per-face tessellation uses internal `_tessellate_occ_shape(occ_face, tol)` (applying `loc.Transformation()`). Zero `cadquery` imports. |
| `vibe_cading/tools/render_png.py` | `_build_polydata_normals` calls `as_solid(obj).tessellate(0.02, 0.2)` (plain `(x, y, z)` tuples). Guards `import vtk` with actionable `ImportError` when VTK is absent. Zero `cadquery` imports. |
| `boolean_diff.py`, `surface_diff.py`, `section_slicer.py`, `check_topology.py`, `check_polar_monotonicity.py`, `face_catalog.py`, `face_distances.py`, `hole_finder.py`, `step_summary.py`, `gen_gallery.py`, `check_backend_isolation.py`, `build.py` | All operate on `Solid` + `OCP` directly with **zero `cadquery` imports**. STEP-path entry points `face_catalog.catalog_faces(path)` and `hole_finder.find_cylindrical_features(path, grid=None)` stay unchanged; canonical in-memory `Solid` helpers are named `check_solid`, `summarise_solid` (catching `(TypeError, ValueError)` from `as_solid` to preserve `StepLoadError`), `catalog_faces_from_solid`, and `find_cylindrical_features_from_solid` across internal callers (`build.py`, `dfam_check.py`, `mcp/tools.py`, tests), while retaining thin compatibility aliases (`check_workplane`, `summarise_workplane`, `catalog_faces_from_wp`, `find_cylindrical_features_from_wp`) accepting `Solid` for external scripts. `surface_diff.py` unpacks plain `(x, y, z)` tessellation tuples (`np.asarray(verts, dtype=float)`). `check_backend_isolation.py` defines **no public classes** (keeping `engine_api.json` unchanged in PR 1). `gen_gallery.py` normalizes `hinge.leaf_a`/`leaf_b` via `Solid.from_native` in PR 1 (direct `Solid` in PR 2) and exports `.stl` via `Solid.export_stl(...)` + VTK PNG. `build.py` calls `solid.export_step(out_path)`. |
| `vibe_cading/tools/check_visual_contract_freshness.py` & `visual_contracts.toml` | PR 3 adds optional `backend = "cadquery" \| "build123d"` (default `"cadquery"`) to `[[contract]]` entries (`Contract.__init__` types `backend: str = "cadquery"` — NOT `Literal`, preserving the 44-site `Literal` invariant in `engine_api.json`) and `--backend {all,cadquery,build123d}` CLI filter (coverage gate always checks full manifest; both freshness verification and `--update` honor `--backend`). |
| `vibe_cading/mcp/tools.py` | `compile_model`, `inspect_model`, `section_model`, `check_interference` all use `Solid.export_step` / `export_stl` / `export_svg` / `bounding_box` / `volume` / `solid_count` / `translate` / `rotate_xyz`, explicitly mapping `bb.xlen`/`ylen`/`zlen` → `xspan`/`yspan`/`zspan` to preserve the `TOOL_CONTRACT_VERSION = "1.1"` wire snapshot (`tests/mcp/test_tool_contract_snapshot.py`). In PR 2 (`T11`), `mcp/tools.py:502` catches `except (ValueError, TypeError) as exc:` so unwrapped-handle errors from strict `resolve_solid` map to `_ToolError("model_error", ...)`. Zero `cadquery` imports. |
| `pyproject.toml` | `[project].dependencies` keeps `"cadquery"` for `0.5.x`; `[project.optional-dependencies]` adds `build123d = ["build123d>=0.12,<1.0"]`. Version progression: PR 1 unchanged (`0.4.3`), PR 2 `0.5.0`, PR 3 `0.5.1`. |
| `requirements-ci-build123d.txt` | Pins `build123d==0.12.0`, `pytest`, `numpy` (zero `cadquery`, zero `cadquery-ocp`, zero `vtk`). |
| `docker/Dockerfile` | Multi-stage: `base` (`python:3.11-slim` + system libs + `gh` + non-root user creation, staying `root` with no `USER` directive) → `build123d` (`RUN pip install --no-cache-dir build123d==0.12.0 ocp_vscode` as `root`, then `USER ${USERNAME}`) and final default stage `cadquery` (`RUN pip install --no-cache-dir cadquery==2.8.0 ocp_vscode` as `root`, then `USER ${USERNAME}`). |


---

## Implementation Plan

All implementation PRs branch from `main` after `feat/agent-self-verify-tooling` merges (or rebase cleanly onto post-merge `main`). Tasks are atomic, sequenced, and grouped by PR.

### PR 1 — Phase 1: `vibe_cading.geometry`, Unified Protocols, Pure-OCP Tools & Isolation Guard *(no `pyproject.toml` version bump; `engine_api.json` unchanged)*

- [ ] **T1** – Create `vibe_cading/geometry/` (`__init__.py`, `bbox.py`, `solid.py`, `io.py`, `_interop.py`): implement `BBox`, `Solid`, `GeometryError`, `import_step` (setting `"xstep.cascade.unit", "MM"`, calling `reader.TransferRoots()` + `reader.OneShape()`, guarding `IsNull()` / `is_empty`), `export_step` (setting **both** `"xstep.cascade.unit", "MM"` and `"write.step.unit", "MM"`), `export_stl` (`writer.ASCIIMode = ascii`), zero-copy `_interop` with `sys.modules` zero-import dispatch, `copy=True` transforms, `BRepBuilderAPI_Copy` self-aliasing guard, nested-compound `Solid.is_empty`, `Solid.empty()`, `Solid.compound()`, and outward-wound `tessellate()` (pinning `isRelative=True` matching CadQuery `Shape.mesh()`, applying `loc.Transformation()` via internal `_tessellate_occ_shape`). Ensure zero top-level `OCP`/`cadquery`/`build123d` imports.
- [ ] **T2** – Implement canonical pure-OCP HLR SVG renderer in `vibe_cading/geometry/svg.py` (`NAMED_VIEWS`, `DEFAULT_VIEWS`, `render_svg`, `export_svg`, string-level `fix_svg_viewport` and `round_svg_coords`, exact `stroke-dasharray="{stroke_width},{stroke_width}"` / `-1.0 -> 1.0 / unitScale`) per Contract 2 and wire `Solid.to_svg()` / `Solid.export_svg()`.
- [ ] **T3** – Add `ProfileSpec` and `resolve_profile(profile: ProfileSpec = None) -> ToleranceProfile` to `vibe_cading/print_settings.py`. Preserve `vibe_cading/__init__.py`'s two-level discipline (zero eager imports of `print_settings` or `geometry`, preventing `load_env_file()` side effects on bare `import vibe_cading`).
- [ ] **T4** – Create canonical `vibe_cading/protocols.py` (`PartProtocol`, `CutterProtocol`, `ScrewProtocol`, `NutProtocol`, `JointProtocol`, `FastenerDriveProtocol`, `FastenerDrive`, `ColorSpec`, `AssemblyPiece`) matching live signatures verbatim; replace `mechanical/protocols.py` and `mechanical/{screws,nuts,joints}/protocol.py` with zero-`cadquery` re-exports; convert `mechanical/{screws,nuts,joints}/__init__.py` to PEP 562 lazy `__getattr__` + `__all__` so importing family `protocol.py` re-exports never loads `cadquery`.
- [ ] **T5** – Migrate `vibe_cading/tools/step_primitives.py` (`LoadedStep(solid, occ_compound)` kept as a `NamedTuple` so PR 1 leaves `engine_api.json` byte-identical, `load_step` via `import_step`, `as_solid` with `as_shape` alias, `rotate_xyz`, lazy `OCP` in `face_area`) and `vibe_cading/tools/model_loader.py` (re-export `NAMED_VIEWS` from `vibe_cading.geometry.svg`, `pieces_to_solid`, `load_target_pieces` / `explode_pieces` / `load_target_solid` on `Solid`; preserve live keyword-only signature `resolve_solid(instance, *, missing: str = "raise")` raising **`ValueError`** on `missing="raise"`, with PR 1 transitional `Solid.from_native()` wrapping in `resolve_solid` and `load_assembly`).
- [ ] **T6** – Migrate all remaining tools and `build.py` to `Solid` + pure OCP with **zero `cadquery` imports**: `build.py`, `preview.py` (`_annotate_svg` via `solid.bounding_box()`, retaining thin `Path`-mutating `_fix_svg_viewport` / `_round_svg_coords` wrappers), `step_preview.py` (calling `load_step(...).solid.export_svg(...)`, bringing 3-dp rounding in line with `preview.py`), `view.py` (`ocp_vscode.show(*[s.to_ocp() ...])` smoke-tested inside Docker on single solid + multi-body `TopoDS_Compound`; `--export` via `Solid.compound(solids).export_step(...)`; PR 1 transitional `Solid.from_native()` in `view_demo`/`view_assembly`/`view_single`/`view_multiple`), `dfam_check.py` (all 7 checks pure OCP using `BRepGProp_Face(face).Normal(u, v, p, vn)` for native `TopAbs_REVERSED` handling and internal `_tessellate_occ_shape`), `render_png.py` (`as_solid(obj).tessellate(0.02, 0.2)` + graceful `vtk` `ImportError`), `boolean_diff.py`, `surface_diff.py` (unpack plain `(x, y, z)` tessellation tuples via `np.asarray(verts, dtype=float)`), `section_slicer.py`, `check_topology.py` (`check_solid` + `check_workplane` alias), `check_polar_monotonicity.py`, `face_catalog.py` (keep STEP-path `catalog_faces(path)` unchanged; canonical in-memory `catalog_faces_from_solid` + `catalog_faces_from_wp` alias), `face_distances.py`, `hole_finder.py` (keep STEP-path `find_cylindrical_features(path, grid=None)` unchanged; canonical in-memory `find_cylindrical_features_from_solid` + `find_cylindrical_features_from_wp` alias), `step_summary.py` (`summarise_solid` catching `(TypeError, ValueError)` from `as_solid` to preserve `StepLoadError` + `summarise_workplane` alias), `gen_gallery.py` (PR 1 transitional `Solid.from_native()` on `hinge.leaf_a`/`leaf_b`, exporting `.stl` via `Solid.export_stl(...)` + VTK PNG), and `vibe_cading/mcp/tools.py` (updating callers to `catalog_faces_from_solid` / `find_cylindrical_features_from_solid`, and mapping `bb.xlen`/`ylen`/`zlen` → `xspan`/`yspan`/`zspan` to preserve `TOOL_CONTRACT_VERSION = "1.1"`).
- [ ] **T7** – Exclude `vibe_cading/geometry` in `vibe_cading/tools/gen_engine_api.py`, reject `vibe_cading.geometry.*` FQNs in `vibe_cading/tools/validate_engine_api.py`, and mirror `exclude=[... / "mcp", ... / "geometry"]` in `tests/tools/test_engine_api_allowed_values.py`'s `records` fixture. Implement `vibe_cading/tools/check_backend_isolation.py` (**zero public classes** so PR 1 leaves `engine_api.json` unchanged) scoped to PR 1's Layer A & Layer B module lists (Contract 6) and wire it into `.github/workflows/ci.yml` `lint` job.
- [ ] **T8** – Add `tests/test_geometry.py` (including D4 golden fixture `tests/fixtures/canonical_box_with_hole_iso_ne.svg` verified from CadQuery), `tests/test_backend_isolation.py`, and `tests/test_view_export.py`; remove top-level `import cadquery` and CadQuery model imports from `tests/tools/test_surface_diff.py` and `tests/tools/test_dfam_check.py` (building synthetic shapes via pure OCP + `Solid`, calling `find_cylindrical_features_from_solid`, verifying `isRelative=True` tessellation parity, and gating CadQuery-model cases with `pytest.importorskip("cadquery")`); update `tests/tools/test_render_png.py`, `tests/test_tolerance_profile.py` (real shipped profiles `"cnc"`/`"resin_precise"`/`"petg"` + `pytest.importorskip("cadquery")` on `AxleHoleGauge` at line 900), and `tests/mcp/test_tools.py`. Run PR 1 merge gates (`check_visual_contract_freshness.py` 42/42 zero drift, `build.py --check-topology` 19/19, `gen_engine_api.py --check` zero diff, `check_backend_isolation.py`, `check_mcp_import_isolation.py`, full `pytest`).

### PR 2 — Phase 2: Protocol Drift Fixes, Clean `Solid` Model Cutover & `engine_api.json` Schema `1.2` *(bumps `pyproject.toml` `0.4.3 -> 0.5.0`)*

- [ ] **T9** – Apply all OQ3 protocol, kernel-free data, PEP 562 lazy leaf package, and profile-resolution fixes:
  - `vibe_cading/mechanical/screws/constants.py`: extract `METRIC_SIZES` and `IMPERIAL_SIZES` into a pure-data module (re-exported by `screws/metric.py` and `screws/imperial.py`); update `vibe_cading/tools/calibrate.py:712` source-file reference from `metric.py:23` to `constants.py`.
  - `vibe_cading/mechanical/screws/drives.py`: replace `FastenerDrive(ABC)` with `FastenerDrive` re-export from `vibe_cading.protocols` and add explicit `__all__ = ["FastenerDrive", "HexDrive", "SlottedDrive", "PhillipsDrive", "TorxDrive"]`; `HexDrive`/`SlottedDrive`/`PhillipsDrive`/`TorxDrive` return `Solid` (accepting `profile: ProfileSpec = None` for protocol conformance while continuing to ignore `profile` per `drives.py:62-63`).
  - `vibe_cading/mechanical/magnets.py`: implement `to_cutter(self, profile: ProfileSpec = None) -> Solid` on `DiscMagnet` and `BarMagnet`, remove `.pocket()`, update `DiscMagnet.demo()`.
  - `vibe_cading/mechanical/holes.py`: update all 7 classes to `profile: ProfileSpec = None`, update all 7 `@property def tolerance` properties to return `resolve_profile(self._profile)` (preventing `NoneType` crash on `.solid`), preserve two-tier precedence `resolve_profile(self._profile if profile is None else profile)` in `to_cutter()`, and return `Solid`.
  - `vibe_cading/mechanical/hinge.py`: `PrintInPlaceHinge` uses `resolve_profile(profile)`; `leaf_a`, `leaf_b`, and `solid` (`Solid.compound((self.leaf_a, self.leaf_b))`) return `Solid`.
  - `vibe_cading/lego_adapters/servos/shaft.py`: update `Shaft.to_cutter(self, profile: ProfileSpec = None, *, clearance: float | None = None, extend_up: float = 0.0, extend_down: float = 0.0) -> Solid`.
  - `vibe_cading/mechanical/bearings.py`: `solid`, `outer_pocket`, `shaft_cutter`, and `blind_pocket_dims` all route through `resolve_profile(profile)` (with `Solid` geometry returns); document multi-cutter status.
  - `vibe_cading/mechanical/nuts/{metric,tnut}.py` and `vibe_cading/mechanical/screws/*.py`: `resolve_profile` + `Solid` returns across `.solid`, `.to_cutter()`, and `to_captive_slot()` on `MetricHexNut`, `MetricSquareNut`, and `TNut` (`TNut.to_captive_slot` routed through `resolve_profile(profile)`; `MetricHexNut(fit: str = "captive")` preserved as documented optional kwarg).
  - `vibe_cading/mechanical/gears/{base,spur,helical,rack,bevel}.py` + `gears/__init__.py`: remove `import cadquery` from `base.py`; pure-OCP `bore_cutter(...) -> Solid`; backend-agnostic `mesh_with(...) -> tuple[Solid, Solid]`; convert `SpurGear`, `HelicalGear` (`_build` & `crossed_mesh_with`), `RackGear`, and `BevelGear` (`.solid` & `mesh_with`) to `Solid`; convert `gears/__init__.py` to PEP 562 lazy `__getattr__` + `__all__`.
  - `vibe_cading/rc/wheels/{__init__,hub_interfaces,rim,hub,assembly}.py` + `vibe_cading/rc/wheels/faces/{__init__,protocol,monster_beetle}.py`: `HubInterfaceSpec`/`HubInterface` split (live signatures on `Solid`), import `METRIC_SIZES`/`IMPERIAL_SIZES` from `screws/constants.py`, lazy-import `ClearanceHole`/`CounterboreHole` inside `cut_bolt_*`, `rear_gusset: Solid | None = None`, convert `wheels/__init__.py` (adding `"HubInterfaceSpec"` to `__all__`) and `wheels/faces/__init__.py` (deferring both `MonsterBeetleFace` and `WHEEL_FACES` lazily via `__getattr__` and inside `resolve_wheel_face`) to PEP 562 lazy `__getattr__` + `__all__`, `Solid` across all wheel builders & `RcWheel` (`Solid.compound`).
- [ ] **T10** – Cut over all remaining model modules under `vibe_cading/`, `parts/`, and `experiments/` so every `.solid`, `.to_cutter()`, `.male()`, `demo()`, and `assemble()` returns `Solid` / `list[AssemblyPiece]`, completing the Contract 4 `resolve_profile` consolidation across `rc/arrma_granite_wing_spacer.py`, `rc/freespin_hex_hub.py`, `rc/hex_hub_bearing/{bearing_hex_housing,hex_hub_nut}.py`, `lego/{block,axle_cross_hole_gauge,technic_l_liftarm,cutters/technic_axle_hole}.py`, `lego_adapters/technic_pin_hole_bushing.py`, `lego_adapters/poweredup_hub/{battery_tray,battery_tray_cap,cover,housing,latch_geometry}.py`, `lego_adapters/axle_hex_hub/{compression_collet,hex_insert_hub}.py`, `mechanical/standoffs.py`, and `mechanical/enclosures/pcb_standoff.py`. Apply the Contract 4 material-pinned carve-out to `rc/arrma_223s_esc_mount.py` (`material: ProfileSpec = "petg"`) and `parts/arrma_vorteks_223s/motor_mount_plate.py` (`material: ProfileSpec = "PLA"`, preserving `material` parameter names & defaults while routing through `resolve_profile(material)` and converting `MotorMountPlate` to `@property def solid -> Solid`). Replace empty workplane returns in `HexVentilationGrille`, `SlottedVentilationGrille`, and `PcbStandoffs` (`pcb_standoff.py:38-39`) with `Solid.empty()`. Document `vibe_cading/cq_utils.py` as CadQuery-backend internal utilities.
- [ ] **T11** – Remove the PR 1 transitional `Solid.from_native()` wrapping from `model_loader.resolve_solid` (enforcing strict `isinstance(val, Solid)` when `.solid` is present while preserving `resolve_solid(instance, *, missing: str = "raise")` raising `ValueError` on `missing="raise"`), `load_assembly`, `view.py`, and `gen_gallery.py`; update `vibe_cading/mcp/tools.py:502` to `except (ValueError, TypeError) as exc:` so unwrapped-handle errors map to `_ToolError("model_error", ...)`; expand `check_backend_isolation.py` **Layer A** to `screws/constants.py`, `gears/base.py`, `rc/wheels/faces/protocol.py` and **Layer B** to those three PLUS `rc/wheels/hub_interfaces.py` (matching Contract 6); tighten `tests/test_protocols.py` to assert `isinstance(..., Solid)`, check `inspect.signature` `profile` default `None`, invoke `to_cutter` with both `ToleranceProfile` and `str`, and cover `DiscMagnet`, `BarMagnet`, `FastenerDrive`, `Shaft`, `HubInterfaceSpec`, `HubInterface`, and `WheelFace`.
- [ ] **T12** – Migrate all ~30 test files (including `tests/_geom_probe.py`, `tests/test_cutter_overcut.py:155-160`, `tests/test_hinge.py:184-189`, plus adding the `holes.py` `.tolerance`/`.solid` and two-tier constructor-vs-call-time profile precedence tests) and all 4 `examples/*.py` scripts (`gear_from_iso.py` and `lego_technic_beam.py` become zero-`cadquery` scripts using `Solid.export_step` / `export_svg`).
- [ ] **T13** – Upgrade `vibe_cading/tools/engine_api/extractor.py` to `SCHEMA_VERSION = "1.2"` (additive `"capabilities"` + accurate `"result_accessor"`, intra-repo cross-module AST inheritance resolution for `HelicalGear(SpurGear)` + `self.solid =` belt-and-braces detection, strictly within the exact 5 stdlib imports), update `validate_engine_api.py`, bump `pyproject.toml` to `0.5.0`, regenerate `vibe_cading/engine_api.json`, and update `tests/tools/test_engine_api_allowed_values.py` (schema `1.2` assertions, `test_no_geometry_class_in_committed_artifact`, and updating `test_canonical_drives_tracks_fastener_subclass_roster` at lines `443-457` to check structural `isinstance(..., FastenerDrive)` against `drives.__all__`).
- [ ] **T14** – Refresh all real tracked R13 reference docs: `README.md`, `CONTRIBUTING.md`, `docs/print-tolerances.md` (removing `DiscMagnet.pocket`/`BarMagnet.pocket` and stale `holes.py#L41` anchor; documenting `resolve_profile` and `Shaft.to_cutter`), `docs/screws.md` (migrating `Solid` cut examples and `resolve_profile`), `docs/mcp.md` (schema `1.2` `capabilities`), `docs/viewer.md` (`Solid` & multi-body `--export`), and `docs/lego-technic.md`; run `check_doc_links.py` and all PR 2 merge gates.

### PR 3 — Phase 3: Native `build123d` Pilot (`CableClip`), Zero-CadQuery CI, Multi-Target Docker & Extras *(bumps `pyproject.toml` `0.5.0 -> 0.5.1`)*

- [ ] **T15** – Add `[project.optional-dependencies]` `build123d = ["build123d>=0.12,<1.0"]` in `pyproject.toml` (keeping `"cadquery"` in `[project].dependencies` for `0.5.x`), create `requirements-ci-build123d.txt` (`build123d==0.12.0`, `pytest`, `numpy`), and document zero-CadQuery `build123d` install + advanced dual-backend recipe in `README.md`.
- [ ] **T16** – Refactor `docker/Dockerfile` into multi-stage `base` (creates non-root user while remaining `root` — no `USER` directive in `base`) → `build123d` (`RUN pip install --no-cache-dir build123d==0.12.0 ocp_vscode` as `root`, followed by `USER ${USERNAME}`) and default final stage `cadquery` (`RUN pip install --no-cache-dir cadquery==2.8.0 ocp_vscode` as `root`, followed by `USER ${USERNAME}`). Verify `--target build123d` imports `build123d`, `OCP`, and `ocp_vscode` cleanly with `cadquery` absent.
- [ ] **T17** – Implement native `build123d` pilot part `CableClip` in `vibe_cading/mechanical/enclosures/cable_clip.py` per Dimension Table & Coordinate System (`flange_thickness = 2.70 mm`, raised central stem with `r_fillet = min(0.80, 0.45 * stem_height) = 0.80 mm` S3 fillets, `1.35 mm = 3e` C-arms with full-round semicircular tips, `opening_ratio = 0.88`, `0.20 mm × 45°` accepted B1 bed-face chamfer, 45° teardrop mounting bores along `Y`, lazy `import build123d as bd` inside `_build()` and `to_cutter()`, cached lazy `@property def solid -> Solid`, `to_cutter(profile=None) -> Solid` using two-tier precedence `resolve_profile(self._profile if profile is None else profile)` with `d_hole = mount_hole_diameter + 2.0 * prof.free.radial` returning `Solid.empty()` when `mount_hole_diameter == 0`, `demo()` returning `list[AssemblyPiece]`); convert `vibe_cading/mechanical/enclosures/__init__.py` to PEP 562 lazy `__getattr__` + `__all__` (adding `"CableClip"`); add `vibe_cading.mechanical.enclosures.cable_clip` to `check_backend_isolation.py` Layer B; add optional `backend = "cadquery" | "build123d"` field to `visual_contracts.toml` (`Contract.__init__` types `backend: str = "cadquery"`, NOT `Literal`, preserving the 44-site invariant) + `--backend` filter to `check_visual_contract_freshness.py` (honored by both freshness checking AND `--update`), promote/regenerate the authoritative contract at `visual_contracts/2026-12-15-backend-agnostic-api_design_iso_ne.svg` (`backend = "build123d"`), and add `CableClip`'s row to `docs/print-tolerances.md`. Do NOT register `CableClip` in `build.toml`.
- [ ] **T18** – Bump `pyproject.toml` `0.5.0 -> 0.5.1` and regenerate `vibe_cading/engine_api.json` (`CableClip` appears with `"capabilities": ["solid", "cutter"]`, `"result_accessor": ".solid"`, zero new `Literal` sites so the 44-site invariant stays intact).
- [ ] **T19** – Add `tests/test_build123d_pilot.py` and un-skipped zero-CadQuery MCP tool tests (for `CableClip` & STEP files in `tests/mcp/test_tools.py`): pure-math validation without `build123d` (including `cable_diameter=2.0` boundary test paired with `opening_ratio=0.80`), `PartProtocol`/`CutterProtocol`, `CableClip(profile="petg").to_cutter()` two-tier precedence, all 7 `dfam_check` checks (`report["ok"] is True` and `all(c["ok"] for c in report["checks"].values())`, `--strict-grid`), **3D B-Rep C6 kinematic boolean intersections with positive controls** (seated nominal cable `volume == approx(0.0, abs=1e-4)`, throat-displaced cable positive control `volume > 0.0`, seated M3 SHCS head `volume == approx(0.0, abs=1e-4)`, shifted-inward M3 SHCS collision positive control `volume > 0.0`), D4 cross-backend byte-identity assertion against `tests/fixtures/canonical_box_with_hole_iso_ne.svg`, `check_topology`, `boolean_diff`, `surface_diff`, `section_slicer`, `mcp.compile_model`/`inspect_model`/`section_model`/`check_interference`, zero-copy cross-backend `Solid.cut` with pure-OCP `Gear.bore_cutter` and STEP-imported host plate, and `VIBE_EXPECT_NO_CADQUERY=1` guard asserting `importlib.util.find_spec("cadquery") is None`.
- [ ] **T20** – Add parallel `test-build123d` job to `.github/workflows/ci.yml` (`requirements-ci-build123d.txt`, `VIBE_EXPECT_NO_CADQUERY=1`, running the zero-CadQuery pytest subset AND `python3 vibe_cading/tools/check_visual_contract_freshness.py --backend build123d`) and update `build-and-contracts` to pass `--backend cadquery`; run full PR 3 verification across both CadQuery-only and zero-CadQuery `build123d` environments.

---

## Tests

Every test below specifies both its expected assertion and an explicit **falsifier** (what broken implementation would make the test fail). Rows marked **[PRE-MERGE REPRESENTATIVE-SCALE]** MUST be executed in full prior to merge of the corresponding PR.

| # | Test description | Expected assertion & explicit falsifier | File / location |
|---|---|---|---|
| 1 | `Solid` immutability & OCCT copy guard | `b = a.translate((10, 0, 0))` leaves `a.bounding_box()` identical to pre-call bounds while `b.bounding_box().xmin == a.bounding_box().xmin + 10.0`. **Falsifier**: passing `copy=False` to `BRepBuilderAPI_Transform` mutates `a` in place and fails `a.bounding_box()` equality. | `tests/test_geometry.py` (PR 1) |
| 2 | `Solid` self-boolean aliasing safety | `a.cut(a).is_empty is True`, `a.union(a).volume == pytest.approx(a.volume)`, `a.intersect(a).volume == pytest.approx(a.volume)`. **Falsifier**: omitting `BRepBuilderAPI_Copy` on `IsSame` inputs fails OCCT self-boolean or raises `GeometryError`. | `tests/test_geometry.py` (PR 1) |
| 3 | `Solid.rotate` / `Solid.mirror` conventions & error cases | Rotating an asymmetric box `(0..10, 0..2, 0..1)` by `+90°` around `"Z"` at `(0,0,0)` maps `+X` to `+Y` (`ymin==0, ymax==10, xmin==-2, xmax==0`); mirroring across `"YZ"` negates X; zero vector `(0,0,0)` or invalid plane `"ZZ"` raises `ValueError`. **Falsifier**: reversed rotation sign (CW vs CCW) or radian/degree mixup fails bounds assertion. | `tests/test_geometry.py` (PR 1) |
| 4 | `Solid.compound` vs `Solid.union` & `Solid.empty` (incl. nested empty compounds) | Two touching cubes: `Solid.compound((a, b)).solid_count == 2` and `len(c.solids()) == 2`; `a.union(b).solid_count == 1`. `Solid.empty()` and a compound wrapping an empty compound both report `is_empty is True`, `solid_count == 0`, `volume == 0.0`, `a.cut(Solid.empty()).volume == pytest.approx(a.volume)`. `Solid.from_native(cq.Workplane("XY"))` raises `ValueError`. **Falsifier**: `compound` fusing shapes yields `solid_count == 1`; shallow `TopoDS_Iterator.More()` check misclassifies nested empty compounds as non-empty. | `tests/test_geometry.py` (PR 1) |
| 5 | `Solid.tessellate` outward-normal winding (`loc.Transformation()`, `isRelative=True`) & STEP/STL round-trip | Signed tetrahedron sum `sum(dot(v0, cross(v1, v2)) / 6)` over `solid.tessellate()` triangles (including translated/rotated solids) matches `+solid.volume` within `1%` and bounding box of tessellated vertices matches `solid.bounding_box()` within `0.05 mm`. `export_step` → `import_step` preserves volume and `BBox` within `1e-4 mm` (with `MM` unit header); `export_stl(..., ascii=True/False)` writes valid ASCII and binary STL. **Falsifier**: ignoring `TopAbs_REVERSED` flips signed volume; omitting `loc.Transformation()` shifts vertices to origin; calling nonexistent `SetASCIIMode` raises `AttributeError`. | `tests/test_geometry.py` (PR 1) |
| 6 | `Solid.from_native` zero-import guard | In a clean subprocess where `cadquery` and `build123d` are NOT imported, wrapping a pure-OCP `BRepPrimAPI_MakeBox(1,1,1).Shape()` via `Solid.from_native` leaves `"cadquery" not in sys.modules` and `"build123d" not in sys.modules`. **Falsifier**: unconditionally importing `cadquery` inside `_interop.extract_ocp_shape` trips `sys.modules` assertion. | `tests/test_geometry.py` (PR 1) |
| 7 | `resolve_profile`, `PRINT_PROFILE` honoring, `holes.py` `.tolerance` / `.solid` & two-tier precedence | `resolve_profile(None)` tracks `monkeypatch.setenv("PRINT_PROFILE", "cnc")`; `resolve_profile("petg")` and `resolve_profile("resin_precise")` return distinct shipped profiles; `resolve_profile(prof)` returns same object; `resolve_profile(123)` raises `TypeError`. Under `pytest.importorskip("cadquery")` in PR 2: `ClearanceHole(3.0, 5.0).tolerance`, `.solid`, and `.to_cutter()` plus `PrintInPlaceHinge()` change clearance when `PRINT_PROFILE` switches `"fdm_standard"` → `"cnc"` → `"petg"`; `ClearanceHole(3.0, 5.0, profile="cnc").to_cutter()` honors `"cnc"` even when `PRINT_PROFILE="petg"`, and `.to_cutter(profile="petg")` overrides constructor `"cnc"`. **Falsifier**: un-updated `.tolerance` returning `None` crashes `.solid` with `AttributeError`; hardcoded `"fdm_standard"` ignores `PRINT_PROFILE`; dropping `self._profile` precedence causes `ClearanceHole(..., profile="cnc").to_cutter()` to return `"petg"` dimensions. | `tests/test_tolerance_profile.py` (PR 1 & PR 2) |
| 8 | `check_backend_isolation.py` positive & negative controls | Running checker on clean repo exits `0`; planting a synthetic `import cadquery` inside a temp file scanned by Layer A exits `1` naming `file:line`; Layer B clean-subprocess check verifies zero `cadquery`/`build123d`/`OCP` in `sys.modules` (staged per PR 1/PR 2/PR 3, including bare `import vibe_cading` not executing `load_env_file()`, family `protocol.py` re-exports, `gears.base`, `hub_interfaces`, `faces.protocol`, and `cable_clip`). **Falsifier**: broken AST walker, eager parent `__init__.py` import, or eager `vibe_cading/__init__.py` import fails Layer A/B. | `tests/test_backend_isolation.py` (PR 1–3) |
| 9 | `view.py --export` multi-body STEP preservation & Docker `ocp_vscode` smoke | Exporting `RcWheel` or `view_multiple` (2 bodies) via `--export out.step`, then re-importing via `import_step(out)`, yields `solid_count == 2` and preserves sum of volumes. Inside Docker (`T6`), `ocp_vscode.show(*[s.to_ocp() ...])` succeeds on both a single solid and multi-body `TopoDS_Compound` (`PrintInPlaceHinge`, `RcWheel`). **Falsifier**: boolean `.union()` collapses touching bodies to `solid_count == 1`. | `tests/test_view_export.py` (PR 1) |
| 10 | `dfam_check.py` & `render_png.py` backend neutrality (zero-CQ pure-OCP tests) | Pure-OCP synthetic shapes (`BRepPrimAPI_MakeBox`, overhangs, bridges, thin walls) pass all `tests/tools/test_dfam_check.py` checks with zero `cadquery` import (verifying `BRepGProp_Face.Normal` catches reversed-face overhangs and calling `find_cylindrical_features_from_solid`); CadQuery-model tests gated with `pytest.importorskip("cadquery")`. `render_png.py` renders valid PNGs on `Solid` and raises explicit `ImportError` mentioning `vtk` when `vtk` is blocked via `monkeypatch.setitem(sys.modules, "vtk", None)`. **Falsifier**: wrong normal sign misses reversed-face overhangs; unguarded `import vtk` or `v.x` attribute fails on plain `(x, y, z)` tuples. | `tests/tools/test_dfam_check.py`, `tests/tools/test_render_png.py` (PR 1) |
| 11 | Strict structural protocols & OQ3 drift checks | Every `PartProtocol`, `CutterProtocol`, `ScrewProtocol`, `NutProtocol`, `JointProtocol`, `FastenerDrive`, `HubInterfaceSpec`, `HubInterface`, `WheelFace` instance passes `isinstance(..., Protocol)` (including all 5 screw classes, all 4 nut classes, all 4 drive classes, both joints, both hub interfaces), returns `Solid` (including `to_captive_slot()` on `MetricHexNut`/`MetricSquareNut`/`TNut`), has `profile` param defaulting to `None` in `inspect.signature`, accepts both `ToleranceProfile` and `str` (including `Bearing.blind_pocket_dims` and `TNut.to_captive_slot`), and `DiscMagnet`/`BarMagnet` have no `.pocket` attribute. **Falsifier**: any fabricated protocol property, unwrapped `cq.Workplane`, missing `profile=None` (like pre-fix `Shaft`), or leftover `.pocket()` fails immediately. | `tests/test_protocols.py` (PR 2) |
| 12 | `engine_api.json` Schema `1.2`, cross-module AST inheritance, & `geometry/` exclusion | `SCHEMA_VERSION == "1.2"`; top-level keys strictly `{"schema_version", "classes"}`; record keys strictly `{"module", "name", "fqn", "doc", "constructors", "result_accessor", "capabilities"}`; `LegoTechnicBeam` & `HelicalGear` & `MotorMountPlate` → `capabilities=["solid"]`, `result_accessor=".solid"`; `MetricMachineScrew` → `["solid", "cutter"]`, `".solid"`; `HexDrive` → `["cutter"]`, `".to_cutter()"`; `DovetailJoint` → `["solid", "cutter", "male"]`, `".solid"`; `ToleranceProfile` & `WheelSpec` → `[]`, `None`; zero `vibe_cading.geometry.*` entries in committed artifact; validator rejects mismatched `capabilities`/`result_accessor` and rejects any `vibe_cading.geometry.*` FQN; `extractor.py` imports remain strictly pure stdlib; `test_canonical_drives_tracks_fastener_subclass_roster` passes via structural protocol check against `drives.__all__`. **Falsifier**: same-module-only AST lookup demotes `HelicalGear` to `result_accessor: null`; unexcluded `Solid`/`BBox` or stale `".solid"` fallback on `WheelSpec` fails assertion. | `tests/tools/test_engine_api_allowed_values.py` (PR 2) |
| 13 | `CableClip` `build123d` pilot, DfAM, 3D C6 kinematics, tooling & zero-copy interop | Pure-math `__init__` validation rejects invalid `opening_ratio`/`wall_thickness`/`flange_thickness`/`flange_length`/`width` and non-retaining `2 * opening_ratio * r_inner >= cable_diameter` without importing `build123d` (and accepts `cable_diameter=2.0, opening_ratio=0.80`); `isinstance(clip, (PartProtocol, CutterProtocol))`; `CableClip(profile="petg").to_cutter()` honors `"petg"` two-tier precedence; `clip.solid` passes `check_topology` (`solid_count == 1`) and all 7 `dfam_check` checks (`report["ok"] is True` and `all(c["ok"] for c in report["checks"].values())`, `--strict-grid`); **3D B-Rep C6 kinematic boolean intersections with positive controls**: (1) seated nominal cable cylinder at `(0, y_center)` → `clip.solid.intersect(cable_seated).volume == pytest.approx(0.0, abs=1e-4)`, (2) throat-displaced cable positive control at `(0, tip_cy)` → `volume > 0.0`, (3) seated M3 SHCS head (`Ø5.5 × 3.0 mm` at `(±ear_x, Y ∈ [flange_thickness, flange_thickness + 3.0], Z = width / 2)`) → `volume == pytest.approx(0.0, abs=1e-4)`, (4) shifted-inward M3 SHCS head positive control → `volume > 0.0`; `boolean_diff`, `surface_diff`, `section_slicer`, `mcp.compile_model`, `mcp.inspect_model`, `mcp.section_model`, `mcp.check_interference` all succeed; subtracting `clip.to_cutter()` from a STEP-loaded host plate and `Gear.bore_cutter(RoundBore(3.0), 10.0)` from a `build123d` solid succeeds zero-copy with exact expected volume reduction; `mount_hole_diameter=0.0` yields `clip.to_cutter().is_empty is True`. **Falsifier**: inverted opening, shifted bore, or overhanging arm fails 3D C6 intersection or `checks["c1"]["ok"]`; `< 2e` wall sliver fails `checks["c3"]["ok"]`; wrong `d_hole` or broken zero-copy unwrap fails `Solid.cut` volume delta. | `tests/test_build123d_pilot.py`, `tests/mcp/test_tools.py` (PR 3) |
| 14 | **D4 Cross-Backend SVG Byte-Identity** | Identical `20 × 12 × 8 mm` box with `Ø6 mm` through-hole built natively in CadQuery (`tests/test_geometry.py` in `test` job) and natively in `build123d` (`tests/test_build123d_pilot.py` in `test-build123d` job) both emit `.to_svg("iso_ne").encode("utf-8")` **byte-for-byte identical** to committed `tests/fixtures/canonical_box_with_hole_iso_ne.svg`. **Falsifier**: any kernel-dependent edge/transform/stroke-dasharray drift breaks exact byte equality across the two CI jobs. | `tests/test_geometry.py` (PR 1), `tests/test_build123d_pilot.py` (PR 3) |
| 15 | **[PRE-MERGE REPRESENTATIVE-SCALE]** Canonical pure-OCP HLR SVG visual-contract freshness | `python3 vibe_cading/tools/check_visual_contract_freshness.py` (PR 1–2: **42/42** registered contracts; PR 3: `--backend cadquery` **42/42** + `--backend build123d` **1/1** `CableClip`, covering all tracked `visual_contracts/*.svg` files with **0 bytes drifted** and zero `cadquery` in `preview.py`). **Falsifier**: wrong `stroke-dasharray` (`strokeWidth / unitScale`), HLR edge ordering, tolerance, `viewBox`, or 3-dp rounding fails with non-zero exit code. | CLI gate (PR 1, PR 2, PR 3) |
| 16 | **[PRE-MERGE REPRESENTATIVE-SCALE]** Full `build.py` topology & STEP rebuild | `python3 build.py --check-topology --ignore-override vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountAssembly=1 --ignore-override experiments.slipper_gear.directional.steep.SlipperGearSteep=5 --ignore-override vibe_cading.mechanical.hinge.PrintInPlaceHinge=1` exits `0` across all **19** `build.toml` entries. **Falsifier**: any model returning an unwrapped `cq.Workplane`, broken compound, or altered solid count fails the build gate. | CLI gate (PR 1, PR 2, PR 3) |
| 17 | **[PRE-MERGE REPRESENTATIVE-SCALE]** Full CadQuery-env test suite, conformance, examples & static checks | `python3 -m pytest tests/ -n auto -v`, `tests/mcp/test_stdio_smoke.py`, `tests/mcp/test_tool_contract_snapshot.py`, `python3 vibe_cading/tools/check_reference_conformance.py`, `python3 vibe_cading/tools/check_backend_isolation.py`, `python3 vibe_cading/tools/check_mcp_import_isolation.py`, `python3 vibe_cading/tools/gen_engine_api.py --check`, `python3 vibe_cading/tools/validate_engine_api.py`, `python3 vibe_cading/tools/check_doc_links.py`, and running all 4 `examples/*.py` all exit `0`. **Falsifier**: any stale `cq.Workplane` test, leaked `cadquery` import, broken example, stale doc link, or `CableClip` eager `build123d` import fails `test_imports.py` or static checks. | CLI & CI `lint` / `test` / `build-and-contracts` / `engine-api` jobs (PR 1–3) |
| 18 | **[PRE-MERGE REPRESENTATIVE-SCALE]** Zero-CadQuery `build123d` CI environment verification | In clean `requirements-ci-build123d.txt` venv with `VIBE_EXPECT_NO_CADQUERY=1`: `importlib.util.find_spec("cadquery") is None`, full zero-CadQuery pytest suite (`test_geometry.py`, `test_backend_isolation.py`, `test_build123d_pilot.py`, `test_tolerance_profile.py`, `test_surface_diff.py`, `test_dfam_check.py`, `mcp/test_tools.py`) collects cleanly and exits `0`, AND `python3 vibe_cading/tools/check_visual_contract_freshness.py --backend build123d` exits `0`. **Falsifier**: any top-level `import cadquery` in test files, eager parent `__init__.py` import, or transitive `cadquery` import in geometry, tools, MCP, `Gear.bore_cutter`, or `CableClip` raises `ModuleNotFoundError` and fails collection/execution. | CI `test-build123d` job (PR 3) |

---

## Success Criteria

1. `vibe_cading.geometry` (`Solid`, `BBox`, `GeometryError`, `import_step`, pure-OCP `svg`) is implemented with zero top-level `OCP`/`cadquery`/`build123d` imports and passes all immutability, aliasing, compound, tessellation (`loc.Transformation()`, `isRelative=True`), STEP unit-header, and STL round-trip tests.
2. All **42** registered `visual_contracts.toml` contracts (43 tracked `.svg` files total, 1 coverage-exempt assembly SVG) verify with **0 bytes drifted** under `check_visual_contract_freshness.py` using the pure-OCP HLR renderer (`vibe_cading/geometry/svg.py`) with zero `cadquery` imports in `preview.py`, and D4 cross-backend byte-identity is proved by `tests/fixtures/canonical_box_with_hole_iso_ne.svg` matching in both CadQuery and `build123d` CI jobs.
3. `check_backend_isolation.py` (staged Layer A AST + Layer B clean-subprocess `sys.modules` guard) passes in CI with zero `cadquery` or `build123d` imports across core geometry (except function-local `_interop.py`), protocols, `print_settings.py`, `screws/constants.py`, `gears/base.py`, `rc/wheels/faces/protocol.py`, all `vibe_cading/tools/`, `vibe_cading/mcp/`, and `build.py`, and zero transitive `cadquery`/`OCP` loading on bare `import vibe_cading` or backend-neutral submodule imports (via PEP 562 lazy leaf `__init__.py`).
4. All ~80 `.solid`, 30 `.to_cutter()`, 2 `.male()`, 29 `demo()`, and 2 `assemble()` model surfaces return `Solid` / `list[AssemblyPiece]`, all OQ3 protocol drifts and Contract 4 `resolve_profile` consolidations (including `holes.py` `.tolerance` + two-tier precedence, `Bearing.blind_pocket_dims`, `to_captive_slot()`, and material-pinned RC carve-outs) are resolved, `view.py --export` writes multi-body STEP compounds, and `build.py --check-topology` passes **19/19**.
5. `engine_api.json` is upgraded to `schema_version: "1.2"` with live-compatible wire keys + `"capabilities"` + intra-repo cross-module AST inheritance (`HelicalGear`, `MotorMountPlate` accurate), zero `vibe_cading.geometry.*` leakage, `gen_engine_api.py --check` + `validate_engine_api.py` green, and `mcp/tools.py` functioning unchanged at `TOOL_CONTRACT_VERSION = "1.1"`.
6. Native `build123d` pilot part `CableClip` passes all 7 `dfam_check --strict-grid` checks (`report["ok"] is True`), all 4 3D B-Rep C6 kinematic boolean intersections (with positive controls), `check_visual_contract_freshness.py --backend build123d`, `check_topology`, `boolean_diff`, `surface_diff`, `section_slicer`, all 4 geometry MCP tools, cross-backend zero-copy `Solid.cut`, and runs inside the parallel zero-CadQuery `test-build123d` CI job with `cadquery` absent, while `test_imports.py` stays green in the CadQuery-only `test` job.
7. `docker/Dockerfile` builds both `--target build123d` and default `--target cadquery` stages cleanly as `root` before switching `USER ${USERNAME}`, with zero `OCP` wheel clobbering and verified `ocp_vscode` + `build123d` operation.

---

## Out of Scope

- Porting the ~80 existing CadQuery models' internal `_build()` geometry implementations to `build123d` (only their public return boundaries convert to `Solid`; internals stay in CadQuery).
- Adding a full B-Rep modeling DSL (`extrude`, `fillet`, `chamfer`, `revolve`, `loft`, sketch primitives) onto `Solid` (models author inside CadQuery, `build123d`, or pure OCP).
- Implementing a non-OCCT geometry kernel (e.g. `manifold3d`, `OpenSCAD`, `SDF`) — the design only preserves architectural room for one at the public boundary.
- Removing `cadquery` from `[project].dependencies` in `pyproject.toml` during `0.5.x` (deferred until the majority of shipped models no longer depend on CadQuery).
- Registering `CableClip` in `build.toml` (requires explicit human confirmation per `vibe/INSTRUCTIONS.md`).
- Modifying `vibe/INSTRUCTIONS.md`, `vibe/agents/`, or `vibe/skills/` (deferred to a dedicated Admin instruction-graph PR).
- Refactoring `vibe_cading/cq_utils.py` into a different module path (retained in place and documented as CadQuery-backend internal utilities).

---

## Known Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Pure-OCP HLR SVG renderer diverges by 1+ bytes on one of the 42 registered visual contracts (edge iteration order, `stroke-dasharray`, curve tolerance, `viewBox` rounding, or float formatting). | Exact OCCT call sequence empirically verified against installed CadQuery 2.8.0 (`HLRBRep_Algo`, `TopTools_IndexedMapOfShape`, `BRepLib.BuildCurves3d_s(..., 1e-6)`, `GCPnts_QuasiUniformDeflection(..., 1e-3, ...)`, `BRepBndLib.AddOptimal_s`, literal `stroke-dasharray="{stroke_width},{stroke_width}"` unless `-1.0`, `pad = 10`, `_COORD_DP = 3`), gated immediately in PR 1 by `check_visual_contract_freshness.py` (42/42, 0-byte drift) and proved cross-backend in PR 3 via `tests/fixtures/canonical_box_with_hole_iso_ne.svg`. |
| Merge conflicts with in-flight `feat/agent-self-verify-tooling` touching `dfam_check.py`, `render_png.py`, `model_loader.py`, `step_primitives.py`, `preview.py`, and `mcp/tools.py`. | PR 1 branches strictly after `feat/agent-self-verify-tooling` merges to `main` (or rebases onto post-merge `main`), and Contracts 6–7 specify exact post-merge symbol shapes (`as_solid` + `as_shape` alias, `rotate_xyz`, `NAMED_VIEWS`, all 7 MCP tools, all 7 DfAM checks). |
| Eager parent `__init__.py` imports (`enclosures`, `gears`, `rc/wheels`, `rc/wheels/faces`, `screws`, `nuts`, `joints`) or `hub_interfaces.py` importing `METRIC_SIZES`/`ClearanceHole` pull `cadquery` in zero-CadQuery CI or Layer B. | Convert all 7 leaf `__init__.py` packages to PEP 562 lazy `__getattr__` + `__all__`, extract `METRIC_SIZES`/`IMPERIAL_SIZES` to kernel-free `screws/constants.py`, lazy-import `ClearanceHole`/`CounterboreHole` inside `cut_bolt_*`, and verify every backend-neutral import path in `check_backend_isolation.py` Layer B and `test-build123d`. |
| `tests/test_imports.py` fails in the CadQuery-only CI `test` job when `CableClip` (`build123d`) is added to `engine_api.json`, or `test-build123d` fails pytest collection on CadQuery test imports. | `CableClip` lazy-imports `build123d` inside `_build()` and `to_cutter()`; `test_surface_diff.py` and `test_dfam_check.py` drop top-level `cadquery` imports and gate CQ-model tests with `pytest.importorskip("cadquery")`; `test_tolerance_profile.py:900` gates `AxleHoleGauge` with `pytest.importorskip("cadquery")`. |
| Changing `holes.py` and `PrintInPlaceHinge` default from `"fdm_standard"` to `profile=None` causes local `.env` drift or breaks constructor-supplied `profile="cnc"` precedence. | `holes.py` preserves two-tier precedence `resolve_profile(self._profile if profile is None else profile)` (covered by Test #7); `check_visual_contract_freshness.py:102` pins `PRINT_PROFILE="fdm_standard"`; `tests/test_cutter_overcut.py:155-160` and `tests/test_hinge.py:184-189` pass `profile=prof` explicitly. |
| `cadquery-ocp` (with VTK) vs `cadquery-ocp-novtk` (without VTK) wheel conflict breaks local environments, `render_png.py`, or `docker/Dockerfile` `USER` permissions. | CI runs two isolated venvs (`requirements-ci.txt` vs `requirements-ci-build123d.txt`, both OCCT 7.9 ABI); `docker/Dockerfile` keeps `base` as `root` and runs `pip install` as `root` before `USER ${USERNAME}` in each leaf stage; `render_png.py` guards `import vtk` with an actionable `ImportError`. |
| `ocp_vscode.show(*[s.to_ocp() ...])` handles raw `TopoDS_Compound` coloring/nesting differently than `cq.Compound`. | Explicit Docker smoke test in PR 1 `T6` against `ocp_vscode` on both a single solid and multi-body `TopoDS_Compound` (`PrintInPlaceHinge`, `RcWheel`) before finalizing `view.py`. |
| PR 2 touches ~110 files and could leave a `.val()` / `cq.Workplane` leak, break `engine-api.yml`, or drift `docs/`. | `model_loader.resolve_solid` enforces strict `isinstance(val, Solid)` in PR 2; `test_protocols.py` verifies `isinstance` + signatures; `check_backend_isolation.py` gates core/tools; `T14` refreshes all real R13 docs gated by `check_doc_links.py`; version progression PR 1 unchanged / PR 2 `0.5.0` / PR 3 `0.5.1` keeps `engine-api.yml` green. |

---

## Design Dialog Log

### Round 1
**TL proposal:**
> Grounded against live source across `vibe_cading/`, `vibe_cading/tools/`, `vibe_cading/mcp/`, `tests/`, `docker/Dockerfile`, `.github/workflows/ci.yml`, `pyproject.toml`, and installed CadQuery 2.8.0 internals. Resolved all 8 Open Questions (OQ1–OQ8) definitively under human-locked decisions D1–D4: immutable pure-OCP `Solid` + frozen `BBox`, pure-OCP HLR SVG renderer, unified `vibe_cading/protocols.py`, zero `cadquery` across all tools/`build.py`/`mcp/tools.py`, `engine_api.json` schema `1.2`, and 3-PR rollout culminating in native `build123d` pilot `CableClip`.

**Requester challenge / contribution:**
> Requirements brief pre-locked decisions D1–D4 and requested definitive resolution of OQ1–OQ8 with zero open alternatives, full Data & Interface Contracts (Domain Integrity Gate = YES), and readiness for Step 3.5 fresh-context independent reviews.

**Resolution:**
> Drafted initial complete brief (`T1`–`T20`) and submitted to three fresh-context independent reviewers (TL, Developer, Designer).

### Round 2 (Post-Step 3.5 Independent Review Revision)
**Independent reviewers' findings (`BLOCK` from TL, Developer, and Designer):**
> Direct live-source verification caught nine concrete defects across the Round 1 draft:
> 1. **Contract 3 Protocols:** Fabricated properties/signatures in `ScrewProtocol`, `NutProtocol`, `JointProtocol`, `HubInterface`, and `cut_bolt_*` that failed `@runtime_checkable` `isinstance()` checks against live implementations; `AssemblyPiece` omitted RGB 3-tuple colors.
> 2. **Contract 2 SVG & Counts:** Wrong `stroke-dasharray` (`strokeWidth / unitScale` instead of literal `strokeWidth,strokeWidth` when `stroke_width != -1.0`); string vs `Path` helper ambiguity in `preview.py`; `_annotate_svg` migration omitted; visual-contract count misstated as 43/43 instead of **42** registered contracts (43 tracked SVGs).
> 3. **Contract 6 & Subpackage Lazy Imports:** `check_backend_isolation.py` scanned/imported PR 2 modules during PR 1 CI; eager parent `__init__.py` files (`screws`, `nuts`, `joints`, `gears`, `rc/wheels`, `rc/wheels/faces`, `enclosures`) and top-level `METRIC_SIZES`/`IMPERIAL_SIZES`/`ClearanceHole` imports in `hub_interfaces.py` leaked `cadquery` in Layer B and zero-CadQuery CI; eager `print_settings` import in `vibe_cading/__init__.py` triggered `load_env_file()` on bare import.
> 4. **Contract 5 `engine_api.json` 1.2:** Fabricated JSON keys (`package_version`, `bases`, `doc_summary`) and wrong class names (`MetricSocketHeadCapScrew`, `GearRack`); same-module-only AST lookup misclassified `HelicalGear(SpurGear)` and `MotorMountPlate` (`self.solid =`); Test #12 misstated `DovetailJoint` capabilities; omitted `bevel.py`, `helical.py`, `PcbStandoffs` empty return, `FastenerDrive.__subclasses__()` test update, and `records` fixture `exclude=`.
> 5. **Phase 3 `CableClip` & D4 Visual Contract:** Nonexistent `ToleranceProfile.loose` / `FitGrade.diameter` attributes and nonexistent test profile names (`"fdm_tight"`, `"fdm_loose"`); omitted flange `Y`-thickness, acute throat tips, brittle ~4–8% PLA bending strain (DfAM S2), misquoted C3/C3b thresholds and invalid lower bounds, missing S3 fillet and B1 chamfer, wrong `dfam_check` key (`status == "pass"` instead of `report["ok"] is True`), and missing D4 cross-backend byte-identity proof + visual-contract pinning.
> 6. **Contract 4 (`resolve_profile`):** Needed explicit two-tier precedence in `holes.py` (`self._profile if profile is None else profile`) and full sweep including `Bearing.blind_pocket_dims` and remaining `rc/`/`lego/`/`poweredup_hub/` raw `get_profile(profile)` callers.
> 7. **Contract 7, OCCT Subtleties, Zero-CQ CI & Docker:** Missing PR 1 transitional `Solid.from_native()` wrapping in `load_assembly`/`view.py`/`gen_gallery.py` and `resolve_solid(missing=...)` semantics; `gen_gallery.py` exports STL+PNG (not SVG); needed OCCT STEP unit statics, `StlAPI_Writer.ASCIIMode` property, `loc.Transformation()` + `_tessellate_occ_shape`, `dfam_check` `TopAbs_REVERSED` normal flip, nested-compound `is_empty`, `ocp_vscode` Docker smoke test, `test-build123d` pytest collection cleanup (`test_surface_diff.py`, `test_dfam_check.py`, `test_tolerance_profile.py:900`, un-skipped zero-CQ MCP tests), `tests/mcp/test_stdio_smoke.py` + `test_tool_contract_snapshot.py` in Test #16, and `USER ${USERNAME}` moved to end of `docker/Dockerfile` leaf stages.
> 8. **Reference Docs (`T14`):** Replaced 3 nonexistent paths with real tracked R13 docs (`README.md`, `CONTRIBUTING.md`, `docs/print-tolerances.md`, `docs/screws.md`, `docs/mcp.md`, `docs/viewer.md`, `docs/lego-technic.md`).

**Resolution:**
> Resolved every blocking and non-blocking finding across all three reviews verbatim against live source: re-grounded Contract 3 on exact live protocol signatures + `ColorSpec`, fixed Contract 2 `stroke-dasharray` and string-vs-Path helpers, staged Contract 6 across PR 1–3 with PEP 562 lazy leaf `__init__.py` + `screws/constants.py` + preserved two-level `vibe_cading/__init__.py`, upgraded Contract 5 with live JSON keys + cross-module AST inheritance + `MotorMountPlate` conversion, redesigned `CableClip` with verified PLA Winkler strain (`1.30% < 1.5%`), `flange_thickness = 2.70 mm`, raised stem + S3 fillets, full-round tips, B1 chamfer, tightened C3/C3b bounds, D4 shared golden SVG fixture, and `visual_contracts.toml` `backend = "build123d"` pinning, completed Contract 4 precedence & sweep, fixed PR 1 transitions / OCCT subtleties / zero-CQ test collection / Dockerfile `USER` placement, and targeted real R13 reference docs. Ready for second-pass fresh-context reviews.

### Round 3 (Post-Second-Pass Condition Closure)
**Independent reviewers' findings (`APPROVE-WITH-CONDITIONS` from TL, Developer, and Designer — zero `BLOCK`s):**
> Empirical checks confirmed 0-byte pure-OCP SVG drift on 5 representative contracts, 0-byte pure-OCP `Gear.bore_cutter` drift on `BevelGear`, and `CableClip` 7/7 `dfam_check --strict-grid` + 3D C6 + Winkler strain `< 1.5%`. Reviewers surfaced bounded blocking conditions and polish items:
> 1. **Function-name collision (`face_catalog.py`, `hole_finder.py`):** STEP-path `catalog_faces(path)` and `find_cylindrical_features(path, grid=None)` already exist; in-memory `Solid` helpers renamed to `catalog_faces_from_solid` and `find_cylindrical_features_from_solid` (keeping `*_from_wp` aliases).
> 2. **Exception types (`model_loader.resolve_solid`, `step_summary.summarise_solid`, `mcp/tools.py`):** Preserved live keyword-only `resolve_solid(instance, *, missing: str = "raise")` raising `ValueError`; updated `T11` to catch `(ValueError, TypeError)` at `mcp/tools.py:502`; updated `summarise_solid` to catch `(TypeError, ValueError)`.
> 3. **Contract 4 (`holes.py` `.tolerance`, material-pinned RC carve-outs, full sweep, `to_captive_slot`, `drives.__all__`):** Required all 7 `holes.py` `@property def tolerance` properties to return `resolve_profile(self._profile)`; carved out `Arrma223sEscMount(material: ProfileSpec = "petg")` and `MotorMountPlate(material: ProfileSpec = "PLA")`; added 4 omitted `get_profile` callers (`technic_l_liftarm`, `technic_pin_hole_bushing`, `motor_mount_plate`, `pcb_standoff`); applied two-tier precedence to `CableClip.to_cutter()`; included `to_captive_slot()` on `MetricHexNut`/`MetricSquareNut`/`TNut`; added explicit `__all__` on `drives.py` and updated `calibrate.py:712` reference to `constants.py`.
> 4. **Contract 6 / `T11` Layer A vs Layer B alignment & lazy `WHEEL_FACES`:** Aligned `T11` and OQ8 PR 2 table with Contract 6 (`hub_interfaces.py` in Layer B only); required lazy `WHEEL_FACES` in `rc/wheels/faces/__init__.py` and `HubInterfaceSpec` in `rc/wheels/__init__.py`.
> 5. **`CableClip` `r_fillet`, 3D C6 kinematic booleans, B1 deviation, & Step 4 preview SVG:** Reconciled `r_fillet = min(0.80, 0.45 * stem_height)` (`0.80 mm` at defaults, Winkler strain `1.42% < 1.5%`), recorded accepted B1 `1h` deviation, clarified `wall_thickness` floor & `cable_diameter = 2.0 mm` pairing, upgraded `T19`/Test #13 C6 to 3D B-Rep boolean intersections with positive controls, and generated/embedded the Step 4 `CableClip` preview SVG (`docs/design_plans/2026-12-15-backend-agnostic-api_cable_clip_preview_iso_ne.svg`, verified 7/7 `dfam_check --strict-grid` and all 4 3D C6 booleans).
> 6. **`build.toml` count & OCCT/`engine_api`/MCP polish:** Corrected `20` → `19` `build.toml` entries across all 7 locations; pinned `isRelative=True` in `Solid.tessellate()`, dual `"xstep.cascade.unit"` + `"write.step.unit"` in `export_step`, `TransferRoots()`/`OneShape()` in `import_step`, `BRepGProp_Face.Normal` in `dfam_check.py`, plain-tuple unpacking in `surface_diff.py`, `bb.xlen`→`xspan` mapping in `mcp/tools.py`, zero public classes in `check_backend_isolation.py`, `NamedTuple` `LoadedStep`, `backend: str = "cadquery"` in `Contract.__init__`, and `--update` honoring `--backend`.

**Resolution:**
> All blocking conditions and non-blocking polish items from all three Round 2 reviews applied cleanly and verified on disk; Step 4 `CableClip` preview SVG generated, verified, and embedded. Ready for fast re-confirmation by the three Round 2 reviewers.

---

## Escalations
<!-- Appended by the Developer during execution if blockers arise; resolved by Designer or TL. -->

---

## Sign-off

### Author sign-off (drafting role — Step 3 termination)
- [x] Domain expert co-sign  *(Domain Integrity Gate = YES; verified and approved by Independent Designer below)*
- [x] Requester sign-off  *(`@admin` orchestrator — requirements R1–R13 and D1–D4 satisfied)*
- [x] TL sign-off  *(architecture brief authored and grounded in live source)*

### Independent reviewer sign-off (fresh-context — Step 3.5 termination)
- [x] Independent TL  *(Round 2 fresh-context review → Round 3 condition closure → re-confirmed **`APPROVE`** 2026-12-15)*
- [x] Independent Developer  *(Round 2 fresh-context review → Round 3 condition closure → re-confirmed **`APPROVE`** 2026-12-15)*
- [x] Independent Designer / Domain Expert  *(Round 2 fresh-context review → Round 3 condition closure + visual SVG verification → re-confirmed **`APPROVE`** 2026-12-15)*

---

## Implementation Status
- [ ] All Implementation Plan tasks completed (every `[ ]` above marked `[x]`)
- [ ] Test suite executed — result: <!-- "N/N tests pass" or paste summary -->
- [ ] No new linter / static-check errors
- Developer note: <!-- one-line summary of what was done and any approved deviations from the plan -->

---

## Post-Implementation Sign-Off

### TL Review
- [ ] **TL sign-off** — implementation matches design; tests pass; no unintended scope creep; strict-ops pass
- TL review notes:

### Domain Expert Review *(required if domain integrity gate is YES; skip if NO)*
- [ ] **Domain expert sign-off** — data contracts, interface schemas, and domain invariants verified against Data & Interface Contracts
- Domain expert review notes:

### Human Final Approval
- [ ] **Human approved** for merge / release
- Human notes:

---

## Independent TL Review
- **Verdict:** **`APPROVE`** (Round 2 `APPROVE-WITH-CONDITIONS` → Round 3 closure re-confirmed `APPROVE`, 2026-12-15).
- **Verified:** Two-layer immutable pure-OCP `Solid`/`BBox` boundary, CadQuery 2.8.0 pure-OCP HLR SVG parity, live protocol signatures (`ScrewProtocol`, `NutProtocol`, `JointProtocol`, `HubInterface`, `WheelFace`), `engine_api.json` schema `1.2` pure-stdlib cross-module AST resolution, PEP 562 lazy leaf packages, staged Contract 6 isolation (`hub_interfaces.py` Layer B only), `face_catalog`/`hole_finder` `*_from_solid` naming, `resolve_solid` `ValueError` + `mcp/tools.py` `(ValueError, TypeError)` mapping, all 7 `holes.py` `@property def tolerance` updates, multi-stage `docker/Dockerfile` `USER` placement, and zero-CadQuery `test-build123d` CI job.

## Independent Developer Review
- **Verdict:** **`APPROVE`** (Round 2 `APPROVE-WITH-CONDITIONS` → Round 3 closure re-confirmed `APPROVE`, 2026-12-15).
- **Empirical checks:** Pure-OCP HLR SVG reproduced 5 representative committed visual contracts with **0-byte drift**; pure-OCP `Gear.bore_cutter` reproduced `BevelGear` visual contracts with **0-byte drift**; `StlAPI_Writer.ASCIIMode` property verified on `OCP 7.9.3.1.1`; `CableClip` passed **7/7 `dfam_check --strict-grid`** checks. All 5 Round 2 blocking conditions (`*_from_solid` collision, `resolve_solid`/`summarise_solid` exceptions, `hub_interfaces.py` Layer B, `r_fillet` formula, `build.toml` count `19`) and 7 non-blocking items verified closed.

## Independent Designer Review
- **Verdict:** **`APPROVE`** (Domain Integrity Gate = YES; Round 2 `APPROVE-WITH-CONDITIONS` → Round 3 closure + rasterized SVG inspection re-confirmed `APPROVE`, 2026-12-15).
- **Empirical & domain checks:** Independent 3D probe of finalized `CableClip` passed **7/7 `dfam_check --strict-grid`**, all 4 3D C6 boolean intersections (`0.000 mm³` seated cable / `2.991 mm³` throat removal; `0.000 mm³` seated M3 SHCS / collision positive control), and PLA Winkler strain (`1.42% < 1.5%`). Direct visual inspection of `docs/design_plans/2026-12-15-backend-agnostic-api_cable_clip_preview_iso_ne.svg` confirmed axis orientation, `+Y` C-saddle, raised stem + `0.80 mm` S3 fillets, `2.70 mm` flat `Y = 0` flange, `Z = 0` `0.20 mm × 45°` B1 chamfer, and `+Z`-apex 45° teardrop bores. All 5 blocking conditions (incl. material-pinned RC carve-outs for `Arrma223sEscMount` / `MotorMountPlate`) and 5 non-blocking items verified closed.
