<h1 align="center">vibe-cading</h1>

<p align="center">
  <b>A parametric Code-CAD engine and engineering-skills toolkit built for AI agents.</b><br>
  Reusable mechanical components — plus adapters that bridge RC hardware to Lego&nbsp;Technic.
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/License-Apache_2.0-blue.svg"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue.svg">
  <img alt="CAD: build123d & CadQuery (deprecating)" src="https://img.shields.io/badge/CAD-build123d%20%7C%20CadQuery%20(deprecating)-orange.svg">
</p>

Built on OpenCASCADE behind a backend-agnostic `vibe_cading.geometry.Solid` public API, **every part is a Python class whose geometry regenerates from typed parameters** — change a number, get a new part.
Standard families (screws, gears, nuts) build straight from real-world size tables, paired with an [MCP server](docs/mcp.md), a zero-`OCP` declarative Design Contract (`vibe_cading/design/`), an offline B-Rep build runner (`vibe_cading/tools/design_build.py`), and five tool-agnostic engineering skills (`vibe/skills/`) so **AI coding agents can design, verify, and ship printable 3D models end to end**.

> **Backend roadmap:** Most existing library models are backed by [CadQuery](https://cadquery.readthedocs.io/), which **we plan to deprecate in favor of [`build123d`](https://build123d.readthedocs.io/)**. All public APIs, protocols, CLI tools, and MCP tools already isolate backends behind `vibe_cading.geometry.Solid` (and pass zero-CadQuery `build123d` CI); **new models should target `build123d`**.

---

## Samples

<table>
  <tr>
    <td align="center" width="50%">
      <a href="assets/sample-gear.stl" title="Click to rotate in 3D"><img src="assets/sample-gear.png" alt="Parametric double-helical (herringbone) gear" width="290"></a><br>
      <sub><b>HelicalGear</b> · <code>double_helix=True, module=1.0, teeth=30</code></sub>
    </td>
    <td align="center" width="50%">
      <a href="assets/sample-lliftarm.stl" title="Click to rotate in 3D"><img src="assets/sample-lliftarm.png" alt="Lego Technic L-liftarm (3×5)" width="200"></a><br>
      <sub><b>LegoTechnicLLiftarm</b> · 3×5 Technic L-liftarm</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/sample-servo.stl" title="Click to rotate in 3D"><img src="assets/sample-servo.png" alt="SG90 servo mount: base plus dovetail clamp" width="240"></a><br>
      <sub><b>ServoMountBase + ServoMountClamp</b> · SG90 → Lego, dovetail-clamped</sub>
    </td>
    <td align="center" width="50%">
      <a href="assets/sample-hinge.stl" title="Click to rotate in 3D"><img src="assets/sample-hinge.png" alt="Print-in-place hinge with countersunk M3 mount holes" width="250"></a><br>
      <sub><b>PrintInPlaceHinge</b> · 2 countersunk M3 holes / leaf</sub>
    </td>
  </tr>
</table>

<p align="center"><sub>🔄 <b>Click any sample</b> to spin the real model in GitHub's interactive 3D viewer.</sub></p>

Each part is a few lines of Python. The geometry is a function of the parameters,
so a part is never a static shape — it's a generator:

```python
from vibe_cading.mechanical.gears.spur import SpurGear

# Parameters drive the geometry — change teeth, get a new gear.
gear = SpurGear.from_iso(module=1.0, teeth=20, face_width=5.0)
gear.solid.export_step("gear.step")   # backend-neutral Solid export
```

---

## Why vibe-cading

- **Parametric by construction.** Every part regenerates from typed constructor
  parameters; there are no frozen meshes. Standard families come from size tables —
  `MetricMachineScrew.from_size("M3", length=12)`, `SpurGear.from_iso(module=1, teeth=20, face_width=5.0)` —
  so one class yields a whole catalogue of real-world parts.
- **Parametric both ways.** Forward is params → part. *Reverse* goes the other
  direction: bring an existing **STEP** file, let the engine's analysis tools
  measure it, and rebuild it as editable parametric code. `boolean_diff` then
  confirms the rebuild matches the original to within ~1% by volume. That's how
  the **SG90 servo body** (`Sg90Servo`) that the servo-mount sample above is
  built around was made: measured from a reference STEP, rebuilt as a parametric
  class. Works best on simple prismatic parts.
- **Print-ready fits.** Real-world *nominal* geometry stays fixed; per-machine,
  per-material clearances live in a separate **tolerance profile** you calibrate once.
  The same model bores a tight hole on one printer and a loose one on another — the
  profile absorbs that, not your code.
- **Built for AI agents.** Ships with an [MCP server](docs/mcp.md), a machine-readable class catalog ([`vibe_cading/engine_api.json`](vibe_cading/engine_api.json) schema `1.3`), a pure-stdlib zero-`OCP` Design Contract ([`vibe_cading/design/`](vibe_cading/design/)) emitting JSON Schema 2020-12, an offline sandbox-ready B-Rep CLI runner ([`vibe_cading/tools/design_build.py`](vibe_cading/tools/design_build.py)), headless shaded PNG sheets & zero-server offline 3D HTML/GLB previews ([docs/viewer.md](docs/viewer.md)), five tool-agnostic engineering skills ([`vibe/skills/`](vibe/skills/): `dfam-fdm`, `structural-integrity`, `material-selection`, `parametric-design-ux`, `mesh-remix`), and an in-repo agentic workflow ([AGENTS.md](AGENTS.md) + fresh-context independent review).
- **RC ↔ Lego Technic.** A library of reusable mechanical components (screws, gears,
  joints, bearings, heat-set inserts, hinges, standoffs) plus adapters that mate RC
  hardware to the 8&nbsp;mm Lego Technic stud grid (motor mounts, ESC holders, axle adapters).

---

## Featured models

Each is parametric — the call below is the *whole* construction.

| Component | Build it | Parametric handle |
|---|---|---|
| Lego Technic beam | `LegoTechnicBeam(length_in_studs=5)` | studs → mm on the 8&nbsp;mm grid |
| Metric machine screw | `MetricMachineScrew.from_size("M3", length=12)` | M2–M5 size table; socket / flat / pan heads, hex / Torx / Phillips drives |
| Spur gear | `SpurGear.from_iso(module=1.0, teeth=20, face_width=5.0)` | ISO module + teeth → involute profile |
| Hex nut | `MetricHexNut.from_size("M3")` | M2–M8 size table |
| Snap-fit joint | `CantileverSnapFit(hook_depth=1.5, retention_angle=90)` | hook geometry; `.male()` solid / `.to_cutter()` cavity |

…plus magnets, enclosures, more fastener and bearing types, the Lego Technic
primitives, and the RC adapters. See [`vibe_cading/`](vibe_cading/) for the full library tree,
and four runnable demos under [`examples/`](examples/).

---

## Quick start

Run inside the provided **Docker container** ([`docker/compose.yaml`](docker/compose.yaml) — Python 3.11 + legacy CadQuery default, or the zero-CadQuery `build123d` Docker stage below) or in a local Python 3.11+ environment with `build123d` or `cadquery` installed:

1. Clone the repo:
   ```bash
   git clone https://github.com/fa-mc/vibe-cading.git
   cd vibe-cading
   ```
2. Start the container (or skip to step 3 if using a local Python environment):
   ```bash
   docker compose -f docker/compose.yaml up -d --build
   docker compose -f docker/compose.yaml exec dev bash
   ```
3. Run an example — writes STEP + SVG to `examples/build/`:
   ```bash
   python3 examples/gear_from_iso.py
   ```
4. *(Optional)* Preview any part as a headless shaded 4-view PNG contact sheet or a zero-server offline 3D HTML/GLB viewer (opens directly via `file://` in any browser, zero server required):
   ```bash
   python3 vibe_cading/tools/render_png.py vibe_cading.mechanical.gears.spur.SpurGear --params module=1.0 teeth=20 face_width=5.0 --sheet
   python3 vibe_cading/tools/render_3d.py vibe_cading.mechanical.gears.spur.SpurGear --params module=1.0 teeth=20 face_width=5.0 --format both
   ```
   Details and options: [docs/viewer.md](docs/viewer.md).
5. **Before your first print**, calibrate your printer + filament profile:
   print [`ProfileCalibrationGauge`](vibe_cading/mechanical/calibration/profile_calibration_gauge.py)
   (optionally fused with Lego Technic cross-slots via `gauges=("m3", "lego_axle")`)
   and run `python3 vibe_cading/tools/calibrate.py` — it writes the calibrated
   values into your gitignored `local/print_profiles_user.json`. You can set a
   global default `PRINT_PROFILE` in `.env` or pick a profile per build via
   `profile = "<name>"` in `local/presets.toml`. (Full guide:
   [docs/print-tolerances.md](docs/print-tolerances.md).)

→ Full dev environment, the local test/lint/export loop (`vibe_cading/tools/export.py`), and
adding your own parts: **[CONTRIBUTING.md](CONTRIBUTING.md)**.

**Just want the library in your own project or agent environment?** It's on PyPI:

```bash
pip install vibe_cading            # the library (legacy CadQuery default; planned deprecation)
pip install "vibe_cading[mcp]"     # + the MCP server for AI agents
```

**Using the recommended `build123d` backend (zero-CadQuery install):**

We plan to deprecate CadQuery in favor of `build123d`. `cadquery==2.8.0` depends on
`cadquery-ocp` (with VTK) whereas `build123d==0.12.0` depends on `cadquery-ocp-novtk`
(without VTK); both wheels install into the same `OCP` namespace, so keep each backend
in its own virtual environment or Docker stage:

```bash
# Clean zero-CadQuery build123d environment (runs Solid, tools, MCP, CableClip):
# Pin build123d==0.12.0 for OCCT 7.9 ABI parity (or use the
# pyproject.toml [build123d] extra range `build123d>=0.12,<1.0`).
pip install --no-deps vibe_cading
pip install "build123d==0.12.0"

# Or build the dedicated build123d Docker stage:
docker build --target build123d -f docker/Dockerfile -t vibe-cading:build123d .
```

<details>
<summary>Co-installing CadQuery and build123d in one local virtualenv (required for Waves 1–5)</summary>

During the `0.10.x` migration transition (Waves 1–5), migrated foundational modules
(`holes.py`, `bearings.py`, `inserts.py`, etc.) run on `build123d`, so unmigrated
CadQuery models that call them require both backends co-installed (the default
Docker stage in [`docker/Dockerfile`](docker/Dockerfile) already sets this up).
Both `cadquery==2.8.0` and `build123d==0.12.0` share the OCCT 7.9 ABI, so install
`cadquery==2.8.0` first (supplying `cadquery-ocp` with VTK) and layer
`build123d==0.12.0` on top without replacing `OCP`:

```bash
pip install cadquery==2.8.0
pip install --no-deps build123d==0.12.0
pip install -r requirements-ci-build123d-deps.txt
```

Migrated models, CLI tools, and MCP continue to run standalone in the zero-CadQuery
`build123d` environment above.

</details>

On headless Linux (cloud servers, CI runners, slim Docker images), CadQuery's
geometry kernel also needs the system OpenGL library — install it once with
`apt install libgl1` (or your distro's equivalent). Desktop Linux, macOS, and
Windows already have it.

---

## Tolerances & fit

Printed fits are printer- and material-dependent. vibe-cading keeps real-world
*nominal* geometry fixed and carries the per-machine clearance separately in a
**tolerance profile** — `fdm_standard`, `resin_precise`, `cnc`, and `petg` ship in-repo,
overridable per printer/filament in gitignored `local/print_profiles_user.json`
and selectable globally via `PRINT_PROFILE` or per build via `profile = "..."`
in `local/presets.toml`.

Calibrate your printer + filament in one print using `ProfileCalibrationGauge`
(composing `M3FitGauge` + optional `TechnicAxleFitGauge`) and
`python3 vibe_cading/tools/calibrate.py`.

→ Full fit-grade model and calibration workflow: **[docs/print-tolerances.md](docs/print-tolerances.md)**.

---

## Learn more

| If you want to… | Read |
|---|---|
| Set up, build, and contribute parts | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Understand tolerances & calibration | [docs/print-tolerances.md](docs/print-tolerances.md) |
| Look up Lego Technic dimensions | [docs/lego-technic.md](docs/lego-technic.md) |
| Look up fastener sizes & fits | [docs/screws.md](docs/screws.md) |
| Drive the engine from an MCP client | [docs/mcp.md](docs/mcp.md) |
| Render shaded PNG sheets & offline 3D HTML/GLB previews | [docs/viewer.md](docs/viewer.md) |
| Browse tool-agnostic CAD/DfAM engineering skills | [vibe/skills/](vibe/skills/) |
| Design a 3D part with an AI agent (lightweight intake & 2D draft) | [vibe/workflows/design-part.md](vibe/workflows/design-part.md) |
| Understand the agentic workflow | [docs/agentic-workflow.md](docs/agentic-workflow.md) |
| **Onboard an AI coding agent** | **[AGENTS.md](AGENTS.md)** → [vibe/INSTRUCTIONS.md](vibe/INSTRUCTIONS.md) |

---

## License

[Apache-2.0](LICENSE) (see [NOTICE](NOTICE) and [LICENSE-FAQ.md](LICENSE-FAQ.md) for a plain-language guide to using and contributing to `vibe-cading`).
