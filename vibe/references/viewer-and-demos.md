# Reference: Chat-Native 3D Previews, `demo()`, and Assemblies

Read this reference before generating on-demand previews, writing a `demo()` classmethod, or creating an assembly module. For CLI flags and examples, see [docs/viewer.md](../../docs/viewer.md).

---

## Dedicated Preview Entry Points (No Inline Viewer Code)

Model class files MUST NOT contain `if __name__ == "__main__":` blocks or `ocp_vscode` imports — keep model files as pure class definitions. Both bans are **CI-enforced**: `vibe_cading/tools/check_no_main_blocks.py` (plus a grep check in `.github/workflows/ci.yml`) forbids `__main__` blocks under `vibe_cading/` (excluding `vibe_cading/tools/`) and `parts/`, and `.github/workflows/ci.yml` forbids any `ocp_vscode` import under `vibe_cading/` or `parts/`.

Use the dedicated chat-native CLI tools under `vibe_cading/tools/`:

```bash
# Zero-server interactive 3D HTML viewer and/or binary glTF 2.0 (.glb) — add --compact for dense assemblies (<2 MB)
python3 vibe_cading/tools/render_3d.py <module.path.ClassName> [--params key=value ...] --compact

# Shaded 4-view PNG contact sheet (on-demand visual check; requires VTK)
python3 vibe_cading/tools/render_png.py <module.path.ClassName> [--params key=value ...] --sheet

# Unified wrapper (svg / png / sheet / both / html / glb + optional --compact / --export PATH.step)
python3 vibe_cading/tools/preview.py <module.path.ClassName> --format html --compact
```

---

## On-Demand Visual Previews

Visual renders are **on-demand**, not mandatory after every geometry edit. Use them when they add concrete value:

- **Interactive 3D inspection (preferred for assemblies, aesthetics & ergonomics):** generate a self-contained zero-server HTML viewer via `vibe_cading/tools/render_3d.py <target> --compact` (works identically in zero-CadQuery `build123d` installs with no VTK, supports `--format both` / `glb` and `--export PATH.step`).
  - **Proxy size limit (~2 MB):** default tessellation (`0.03 mm` / `0.1 rad`) can exceed 2 MB on dense or filleted multi-part assemblies and trip preview-proxy byte limits. Pass `--compact` (sets `--tolerance 0.12 --angular-tolerance 0.22`; explicit `--tolerance` / `--angular-tolerance` flags override) to stay cleanly under 2 MB.
  - **Local vs. headless server sharing:** open locally via `file://`, or on a headless host serve the static directory over the machine's LAN IP (`python3 -m http.server <port> --bind <LAN_IP> -d tmp/preview`) — never share `localhost` or raw `file://` URLs when the user inspects from another machine.
- **Debugging tricky geometry or verifying against a reference:** render a headless 4-view shaded PNG contact sheet via `vibe_cading/tools/render_png.py <target> --sheet` (requires VTK / CadQuery) or pure-OCP SVGs via `preview.py`; use `vibe_cading/tools/section_slicer.py` for blind holes and internal cavities.
- **Clean up scratch:** put ad-hoc renders under `tmp/` (git-ignored) and delete session scratch when done unless the user asked to keep an interactive `.html` / `.glb` preview.

---

## Class-Scoped Demos (`--demo` and `demo()`)

A class may opt into a richer multi-shape demonstration (side-by-side variants, factory configurations, helper-`Solid` cuts, or `to_cutter()` overlays) by defining:

```python
from vibe_cading.protocols import AssemblyPiece  # tuple[Solid, str, ColorSpec]

@classmethod
def demo(cls, **kwargs) -> list[AssemblyPiece]:
    """One-line summary of what the demo demonstrates."""
    instance_a = cls.from_size("M3", length=10, head_type="socket")
    instance_b = cls.from_size("M3", length=10, head_type="flat")
    return [
        (instance_a.solid.translate((-5, 0, 0)), "Socket", "royalblue"),
        (instance_b.solid.translate(( 5, 0, 0)), "Flat",   "gold"),
    ]
```

Trigger with `--demo` on `render_png.py`, `render_3d.py`, or `preview.py`:

```bash
python3 vibe_cading/tools/render_png.py vibe_cading.mechanical.screws.metric.MetricMachineScrew --demo --sheet
python3 vibe_cading/tools/render_3d.py vibe_cading.mechanical.joints.snap_fit.CantileverSnapFit --demo
python3 vibe_cading/tools/render_3d.py <Class> --demo --export tmp/demo.step
```

Each returned tuple is an `AssemblyPiece` — `(Solid, name, color)` — the same triple shape `assemble()` returns; `--params key=value` forwards as `**kwargs`.

- **When to add `demo()`:** only when single-instance rendering is genuinely insufficient (multi-instance comparison, factory preset, helper-`Solid` cut, or `.to_cutter()` overlay). Do not add trivial one-line `cls()` ceremony.
- **Signature contract:** MUST be a `@classmethod` returning `list[AssemblyPiece]` (`def demo(cls, **kwargs) -> list[AssemblyPiece]`, where `AssemblyPiece = tuple[Solid, str, ColorSpec]`). The name `demo` is reserved by `vibe_cading/tools/engine_api/extractor.py` and excluded from `engine_api.json`.

---

## Assembly Modules (`--assembly` / `assemble()`) & `AssemblyProtocol`

For multi-part model classes (e.g., `RcWheel`, `ModularRcWheel`, `TimingBeltDrive`, `ServoMountAssembly`, `PrintInPlaceHinge`), compose parts with the backend-neutral [`Assembly`](../../vibe_cading/geometry/assembly.py) builder (`from vibe_cading.geometry import Assembly`) and implement `to_assembly() -> Assembly` + `assembly_pieces() -> list[AssemblyPiece]` (`AssemblyProtocol`). Plain class targets passed to `render_3d.py`, `render_png.py`, and `preview.py` automatically preserve per-piece names and colors without requiring `--assembly`; `export.py` and `design_build.py` additionally emit XCAF named/colored STEP and synthesized `part.bodies` in 3MF/STEP `ManufacturingIntent`, while `Assembly.to_glb_bytes()` and `design_build.py` also emit Y-up `node.extras["vibe_cading"]` (`explosion_vector`, `material_role`, `material_hint`) and `manifest["parts"]`:

```bash
python3 vibe_cading/tools/render_3d.py vibe_cading.rc.wheels.assembly.RcWheel --compact
```

For cross-class compositions requiring positional offsets, create a dedicated assembly module (e.g. `vibe_cading/lego_adapters/poweredup_hub/assembly.py`) exposing a top-level `assemble() -> list[AssemblyPiece]` returning `(Solid, name, color)` tuples:

```bash
python3 vibe_cading/tools/render_png.py --assembly vibe_cading.lego_adapters.poweredup_hub.assembly --explode Z=15 --sheet
python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.lego_adapters.poweredup_hub.assembly --explode Z=15
```

Use `Assembly` / `AssemblyProtocol` for multi-part classes, `assemble()` for cross-class module compositions, and `demo()` for single-class demonstrations.
