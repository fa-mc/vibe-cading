<h1 align="center">vibe-cading</h1>

<p align="center">
  <b>Engineering-grade parametric Code-CAD built for AI agents.</b><br>
  Verified B-Rep primitives, calibrated print fits, automated DfAM checks, and slicer-ready Manufacturing Intent.
</p>

<p align="center">
  <a href="https://pypi.org/project/vibe-cading/"><img alt="PyPI" src="https://img.shields.io/pypi/v/vibe-cading.svg"></a>
  <a href="https://github.com/fa-mc/vibe-cading/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/fa-mc/vibe-cading/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/License-Apache_2.0-blue.svg"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue.svg">
  <img alt="CAD: build123d" src="https://img.shields.io/badge/CAD-build123d-blue.svg">
</p>

Most AI CAD generators output uneditable meshes or ask an LLM to write raw geometry from scratch — guessing dimensions, hardcoding clearances, and hoping the slicer sorts it out.
**vibe-cading** gives AI coding agents and Python makers a real OpenCASCADE B-Rep stack ([`build123d`](https://build123d.readthedocs.io/) behind a stable `vibe_cading.geometry.Solid` API): **100+ typed mechanical components**, calibrated printer/filament tolerance profiles, closed-loop B-Rep printability checks, and a declarative **Manufacturing Intent** contract embedded directly into `.3mf` and `.step` exports.

---

## Showcase

<table>
  <tr>
    <td align="center" width="50%">
      <a href="assets/sample-gear.stl" title="Click to rotate in 3D"><img src="assets/sample-gear.png" alt="Parametric double-helical (herringbone) gear" width="240"></a><br>
      <sub><b>HelicalGear</b> · <code>double_helix=True, module=1.0, teeth=30</code></sub>
    </td>
    <td align="center" width="50%">
      <a href="assets/sample-beltdrive.stl" title="Click to rotate in 3D"><img src="assets/sample-beltdrive.png" alt="Solved 16T:24T Lego Technic timing belt drive" width="290"></a><br>
      <sub><b>TechnicBeltDrive</b> · Solved <code>16T:24T</code> belt &amp; pulleys on 8&nbsp;mm grid</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/sample-wheel.stl" title="Click to rotate in 3D"><img src="assets/sample-wheel.png" alt="3-piece exploded modular scale RC wheel" width="290"></a><br>
      <sub><b>ModularRcWheel</b> · 3-piece exploded hub, spoked core &amp; mesh faceplate</sub>
    </td>
    <td align="center" width="50%">
      <a href="assets/sample-hinge.stl" title="Click to rotate in 3D"><img src="assets/sample-hinge.png" alt="Print-in-place hinge with countersunk M3 mount holes" width="210"></a><br>
      <sub><b>PrintInPlaceHinge</b> · Calibrated running clearances + M3 screw cutters</sub>
    </td>
  </tr>
</table>

<p align="center"><sub>🔄 <b>Click any sample</b> to spin the real model in GitHub's interactive 3D viewer.</sub></p>

Every part is a typed Python generator — change a parameter, regenerate exact B-Rep geometry, and export straight to `.3mf` or `.step`:

```python
from vibe_cading.mechanical.gears.spur import SpurGear

gear = SpurGear.from_iso(module=1.0, teeth=20, face_width=5.0)
gear.solid.export_3mf("gear.3mf")     # slicer-ready Z-up mm 3MF
gear.solid.export_step("gear.step")   # exact B-Rep STEP
```

---

## Why vibe-cading

- **Compose verified B-Rep primitives, don't hallucinate from scratch.** 100+ typed classes built from real size tables and kinematic solvers — ISO gears, toothed timing-belt drives, metric/imperial screws & nuts, snap-fits, hinges, modular RC wheels, and 8&nbsp;mm Lego Technic parts — indexed in [`vibe_cading/engine_api.json`](vibe_cading/engine_api.json) (schema `1.4`) and exposed over an [MCP server](docs/mcp.md) so agents assemble proven hardware deterministically.
- **Calibrated print fits & zero double-compensation.** Nominal hardware stays fixed while per-printer, per-filament clearances live in a calibrated [`ToleranceProfile`](docs/print-tolerances.md). Exported `.3mf` and `.step` files carry the [**Manufacturing Intent v1.0**](docs/manufacturing-intent.md) contract (baked-in clearances, materials, build orientation, load paths, optional `Metadata/source.step`) so slicers never double-offset your tolerances.
- **Closed-loop B-Rep verification & STEP reverse-engineering.** Catch print and structural failures before slicing with automated DfAM-FDM checks (`dfam_check.py`: overhangs, bridges, thin walls, small holes, layer alignment, floating islands) and zero-FEA B-Rep structural checks (`structural_check.py`: cross-section modulus/ligament/torsion, concave corner `r/t`, cantilever strain, fastener/boss margins, load-axis orientation & interlocks), plus section slicing, boolean interference checks, and offline zero-server 3D HTML/GLB previews ([docs/viewer.md](docs/viewer.md)). Bring an existing **STEP** file and rebuild it as parametric code verified to ~1% by volume (`boolean_diff` / `surface_diff`).
- **Zero-kernel contracts & tool-agnostic engineering skills.** Pure-stdlib [`vibe_cading/design/`](vibe_cading/design/) emits JSON Schema 2020-12 (`DesignSpec` + `ManufacturingIntent`) with zero OCCT import for web frontends and agent routers, backed by an offline sandboxed build runner (`design_build.py`) and five modeling-tool-agnostic engineering skills ([`vibe/skills/`](vibe/skills/): `dfam-fdm`, `structural-integrity`, `material-selection`, `parametric-design-ux`, `mesh-remix`).

---

## Featured models

Each line below is a complete parametric build — browse [`vibe_cading/`](vibe_cading/) for the full tree and [`examples/`](examples/) for runnable scripts.

| Component | Build it | Parametric handle |
|---|---|---|
| ISO gears | `SpurGear.from_iso(module=1.0, teeth=20, face_width=5.0)` | ISO module + teeth → spur, helical, herringbone, bevel & rack profiles |
| Timing belt drives | `TechnicBeltDrive.create(teeth_a=16, teeth_b=24, stud_distance=6.0)` | Two-pulley kinematic solver + matched toothed belt & Technic axle bores |
| Modular RC wheel | `ModularRcWheel(preset="2.2_mt", hub_interface="basher_5bolt", faceplate="mesh")` | 3-piece scale wheel: swappable faceplates, hub standards & axle hexes |
| Fasteners & nuts | `MetricMachineScrew.from_size("M10", length=20, render_threads=True)` | M2–M12 & UNC screws (socket/flat/pan; hex/Torx/Phillips/slotted) & M2–M12 nuts with opt-in `render_threads` & `.to_cutter(fit="threaded")` |
| Snap-fit joint | `CantileverSnapFit(hook_depth=1.5, retention_angle=90)` | `.male()` solid / profile-cleared `.to_cutter()` cavity |
| Lego Technic | `LegoTechnicBeam(length_in_studs=5)` | 8&nbsp;mm stud-grid beams, liftarms, axles & `65414` differential couplers |

---

## Quick start

### 1. Install the library or MCP server (PyPI)

```bash
pip install vibe-cading            # native build123d backend
pip install "vibe-cading[mcp]"     # + stdio MCP server for AI agents
```

Launch the local stdio MCP server (`python3 -m vibe_cading.mcp`) and point Claude Code, Cursor, or any MCP client at `vibe-cading-engine` ([docs/mcp.md](docs/mcp.md)) — or load [AGENTS.md](AGENTS.md) / [vibe/workflows/design-part.md](vibe/workflows/design-part.md) directly into an agent session.

On headless Linux (CI runners, slim Docker images), OpenCASCADE also needs system OpenGL: `apt install libgl1`.

<details>
<summary>Optional: VTK shaded PNGs (<code>render_png.py</code>) or CadQuery interop</summary>

All library models, examples, `dfam_check.py`, `export.py`, `design_build.py`, orthographic SVGs (`preview.py`), and offline 3D HTML/GLB previews (`render_3d.py`) run natively on `build123d` with zero CadQuery dependency. Zero-copy `Solid.from_native()` / `Solid.to_cadquery()` interop remains built in for external CadQuery projects.

Because `build123d==0.12.0` depends on `cadquery-ocp-novtk` while `render_png.py` uses VTK (`cadquery-ocp`), install `cadquery==2.8.0` first and layer `build123d==0.12.0` on top without replacing `OCP` if you need shaded PNG sheets or legacy CadQuery scripts:

```bash
pip install cadquery==2.8.0
pip install --no-deps build123d==0.12.0
pip install -r requirements-ci-build123d-deps.txt
pip install --no-deps vibe-cading

# Or build the opt-in dual-backend Docker stage:
docker build --target cadquery -f docker/Dockerfile -t vibe-cading:cadquery .
```

</details>

### 2. Run from a source clone (examples, CLI tools, Docker)

```bash
git clone https://github.com/fa-mc/vibe-cading.git
cd vibe-cading

# Optional: use the provided Python 3.11 + build123d Docker container
docker compose -f docker/compose.yaml up -d --build
docker compose -f docker/compose.yaml exec dev bash

# Run an example (writes STEP + SVG to examples/build/)
PYTHONPATH=. python3 examples/gear_from_iso.py

# Export a preset as .3mf with embedded Manufacturing Intent v1.0
python3 vibe_cading/tools/export.py --preset technic_beam_5stud --format 3mf

# Run automated B-Rep DfAM printability and structural checks
python3 vibe_cading/tools/dfam_check.py vibe_cading.mechanical.enclosures.cable_clip.CableClip
python3 vibe_cading/tools/structural_check.py vibe_cading.mechanical.enclosures.cable_clip.CableClip

# Open a zero-server offline 3D HTML/GLB preview (works without VTK)
python3 vibe_cading/tools/render_3d.py vibe_cading.mechanical.gears.spur.SpurGear \
    --params module=1.0 teeth=20 face_width=5.0 --format both
```

→ Dev workflow, tests, and contributing parts: **[CONTRIBUTING.md](CONTRIBUTING.md)**.

---

## Tolerances & calibration

Printed fits depend on your printer and filament. `vibe-cading` keeps nominal geometry fixed and stores clearances in a **tolerance profile** — process baselines (`fdm_standard`, `resin_precise`, `cnc`) and FDM material-class starting points (`pla`, `petg`, `tpu_95a`, `tpu_72d`, `abs_asa`) ship in-repo, overridable per printer/filament in gitignored `local/print_profiles_user.json` and selectable via `PRINT_PROFILE` (`.env`) or per preset (`profile = "..."` in `local/presets.toml`).

Before your first precision print, print [`ProfileCalibrationGauge`](vibe_cading/mechanical/calibration/profile_calibration_gauge.py) (`gauges=("m3", "lego_axle")`) and run `python3 vibe_cading/tools/calibrate.py` to write your calibrated profile.

→ Full fit-grade model and calibration guide: **[docs/print-tolerances.md](docs/print-tolerances.md)**.

---

## Learn more

| If you want to… | Read |
|---|---|
| Drive the engine from an MCP client | [docs/mcp.md](docs/mcp.md) |
| Embed Manufacturing Intent v1.0 in `.3mf` / `.step` exports | [docs/manufacturing-intent.md](docs/manufacturing-intent.md) |
| Calibrate printer & filament tolerances | [docs/print-tolerances.md](docs/print-tolerances.md) |
| Preview models in offline 3D HTML/GLB or shaded PNGs | [docs/viewer.md](docs/viewer.md) |
| Browse tool-agnostic CAD/DfAM engineering skills | [vibe/skills/](vibe/skills/) |
| Design a 3D part with an AI agent (ambiguity-gated intake + 2D confirmation) | [vibe/workflows/design-part.md](vibe/workflows/design-part.md) |
| Look up Lego Technic dimensions, fastener sizes, or 3D threads | [docs/lego-technic.md](docs/lego-technic.md) · [docs/screws.md](docs/screws.md) · [docs/threads.md](docs/threads.md) |
| Set up, test, and contribute parts | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Understand the agentic workflow or onboard an AI agent | [docs/agentic-workflow.md](docs/agentic-workflow.md) · [AGENTS.md](AGENTS.md) |
| Check release history & versioning policy | [CHANGELOG.md](CHANGELOG.md) · [docs/releasing.md](docs/releasing.md) |

---

## License

[Apache-2.0](LICENSE) — see [NOTICE](NOTICE) and [LICENSE-FAQ.md](LICENSE-FAQ.md) for a plain-language guide to using and contributing to `vibe-cading`.
