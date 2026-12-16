# Reference: Live OCP Viewer, `demo()`, and Assemblies

Read this reference before pushing geometry to the OCP viewer, writing a `demo()` classmethod, or creating an assembly module. For browser server setup, container networking, and troubleshooting, see [docs/viewer.md](../../docs/viewer.md).

---

## OCP Viewer — Dedicated Entry Point

Model class files MUST NOT contain `ocp_vscode` imports or `if __name__ == "__main__":` viewer blocks — keep model files as pure class definitions. Both bans are **CI-enforced**: `vibe_cading/tools/check_no_main_blocks.py` (plus a grep check in `.github/workflows/ci.yml`) forbids `__main__` blocks under `vibe_cading/` (excluding `vibe_cading/tools/`) and `parts/`, and `.github/workflows/ci.yml` forbids `ocp_vscode` imports anywhere under `vibe_cading/` or `parts/` outside `vibe_cading/tools/view.py` (the sole sanctioned `ocp_vscode` consumer).

`view.py` is a client that pushes to an already-listening standalone `ocp_vscode` server (`python3 -m ocp_vscode --host 0.0.0.0 --port 3939`, interactive browser tab or session viewer; when a session renders interactive 3D directly, that is an acceptable alternative). It aborts with exit `1` when no server is reachable — except under `--export`, which writes the STEP and exits `0`.

```bash
python3 vibe_cading/tools/view.py <module.path.ClassName> [--params key=value ...]
python3 vibe_cading/tools/view.py vibe_cading.rc.servo.sg90.Sg90Servo
python3 vibe_cading/tools/view.py vibe_cading.rc.servo.sg90.Sg90Servo --params body_width=23.0
```

---

## Push to the Viewer After Every Model Change (Standing Instruction)

After any change to model or geometry code, push the affected class or assembly to the live viewer as the closing step of that round. This is a **standing instruction** — it needs no per-turn confirmation and must not be dropped because a round felt small.

**Delegation does not discharge it — the round ends at the report, not at a subagent's return.** If geometry moved anywhere in the round (edited by you, by a spawned subagent, or reverted/restored so the net shape differs from what the viewer last rendered), the agent reporting to the user is responsible for the push and its screenshot proof. *(Why: round 74 of the PoweredUp-hub work re-datumed a housing in a subagent and reported new dims without pushing, leaving the user inspecting stale geometry.)*

**A sender-side success message is not proof of delivery.** The standalone `ocp_vscode` server is a pass-through relay with no buffer: it silently drops payloads when no browser is registered, even while `view.py` prints `Showing <Class>` and exits `0`. What counts as proof is a **round-trip artifact read back from the viewer itself**: capture a screenshot after the push (`ocp_vscode.save_screenshot`) and confirm the file exists and shows the new geometry. Without that, report the push as *attempted*, not *delivered*.

Two mechanics keep this honest:
- **Reset the camera on push (`Camera.RESET`).** A retained camera pose can frame a changed part so it looks unchanged.
- A push helper calling `ocp_vscode` directly may live under `tmp/` (outside the CI-enforced `vibe_cading/**` and `parts/**` scope).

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

Trigger with `--demo`:

```bash
python3 vibe_cading/tools/view.py vibe_cading.mechanical.screws.metric.MetricMachineScrew --demo
python3 vibe_cading/tools/view.py vibe_cading.mechanical.joints.snap_fit.CantileverSnapFit --demo
python3 vibe_cading/tools/view.py <Class> --demo --export tmp/demo.step
```

Each returned tuple is an `AssemblyPiece` — `(Solid, name, color)` — the same triple shape `assemble()` returns; `--params key=value` forwards as `**kwargs`.

- **When to add `demo()`:** only when single-instance `view.py <ClassName> [--params ...]` is genuinely insufficient (multi-instance comparison, factory preset, helper-`Solid` cut, or `.to_cutter()` overlay). Do not add trivial one-line `cls()` ceremony.
- **Signature contract:** MUST be a `@classmethod` returning `list[AssemblyPiece]` (`def demo(cls, **kwargs) -> list[AssemblyPiece]`, where `AssemblyPiece = tuple[Solid, str, ColorSpec]`). The name `demo` is reserved by `vibe_cading/tools/engine_api/extractor.py` and excluded from `engine_api.json`.

---

## Assembly Modules (`--assembly` and `assemble()`)

For cross-class compositions requiring positional offsets, create a dedicated assembly module (e.g. `vibe_cading/lego_adapters/poweredup_hub/assembly.py`) exposing a top-level `assemble() -> list[AssemblyPiece]` returning `(Solid, name, color)` tuples:

```bash
python3 vibe_cading/tools/view.py --assembly vibe_cading.lego_adapters.poweredup_hub.assembly
```

Use `assemble()` for cross-class compositions and `demo()` for single-class demonstrations.
