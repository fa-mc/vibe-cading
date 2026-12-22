# 3D & Shaded Preview Guide (`render_png.py`, `render_3d.py`, `preview.py`)

`vibe-cading` ships **chat-native, zero-server visual preview tools** that work in headless Linux containers, AI chat sessions, and desktop browsers with no IDE extension or background viewer daemon required.

| Need | Tool | Output |
|---|---|---|
| Quick shaded visual check (chat / CI / headless) | `vibe_cading/tools/render_png.py --sheet` | 4-view Phong-shaded PNG contact sheet (`iso_ne`, `iso_sw`, `top`, `front`) |
| Interactive click-to-orbit 3D inspection | `vibe_cading/tools/render_3d.py` | Self-contained offline WebGL `.html` (opens via `file://`, zero CDN) and/or binary glTF 2.0 `.glb` |
| Orthographic hidden-line vector drawings | `vibe_cading/tools/preview.py` | Pure-OCP HLR `.svg` views (also wraps `--format sheet\|png\|html\|glb` and `--export`) |
| Internal cavities / stepped floors | `vibe_cading/tools/section_slicer.py` | 2D cross-section SVGs + numeric edge report |

---

## 1. Shaded PNG Contact Sheets (`render_png.py`)

Best for quick geometry checks inside terminal or chat sessions:

```bash
# Single model class (4-view sheet)
python3 vibe_cading/tools/render_png.py \
    vibe_cading.mechanical.gears.spur.SpurGear --params module=1.0 teeth=20 face_width=5.0 --sheet

# Class demo() comparison (multiple variants/cutters side by side)
python3 vibe_cading/tools/render_png.py \
    vibe_cading.mechanical.screws.metric.MetricMachineScrew --demo --sheet

# Multi-part assembly (with optional exploded view)
python3 vibe_cading/tools/render_png.py \
    --assembly vibe_cading.rc.wheels.assembly --explode Z=15 --sheet
```

Writes `tmp/preview/<Name>_sheet.png` (requires VTK via the opt-in dual-backend / `--target cadquery` install — not bundled in the default zero-CadQuery `build123d` environment; headless on Linux via X11/`DISPLAY`, OSMesa, or EGL).

---

## 2. Zero-Server Interactive 3D Viewer (`render_3d.py`)

Best when you want to orbit, pan, zoom, toggle individual assembly parts, or export a `.glb` for external 3D viewers (Blender, macOS QuickLook, Windows 3D Viewer, web):

```bash
# Self-contained offline HTML viewer (default: tmp/preview/<Name>_3d.html)
python3 vibe_cading/tools/render_3d.py \
    vibe_cading.lego.technic_beam.LegoTechnicBeam --params length_in_studs=5

# Both HTML viewer and standalone binary glTF 2.0 (.glb)
python3 vibe_cading/tools/render_3d.py \
    vibe_cading.mechanical.screws.metric.MetricMachineScrew --demo --format both

# Multi-part assembly + exploded view + compact tessellation (<2 MB for preview proxies) + multi-body STEP export
python3 vibe_cading/tools/render_3d.py \
    --assembly vibe_cading.rc.wheels.assembly --explode Z=15 --compact \
    --export tmp/rc_wheel.step

# Inspect an existing STEP file interactively
python3 vibe_cading/tools/render_3d.py tmp/part.step
```

**Why zero-server HTML + `.glb`:**
- **Pure stdlib + pure OCP** (`Solid.tessellate()`) — works identically in both CadQuery and zero-CadQuery `build123d` environments, with zero VTK or third-party dependencies.
- **Compact mode (`--compact`):** sets `--tolerance 0.12 --angular-tolerance 0.22` (explicit `--tolerance` / `--angular-tolerance` flags override) so dense multi-part assemblies stay comfortably under ~2 MB for chat/preview proxies.
- **Opens directly via `file://` (or over LAN on headless hosts):** zero CDN requests and zero WebSocket drops locally; when inspecting from another machine on a headless Linux host, serve `tmp/preview/` bound to the LAN IP (`python3 -m http.server <port> --bind <LAN_IP> -d tmp/preview`) rather than `localhost` or raw `file://` links.
- Includes CAD Z-up orbit/pan/zoom, view presets (`Iso NE`, `Iso SW`, `Top`, `Bottom`, `Front`, `Right`), wireframe/grid toggles, per-part visibility checkboxes, exact bounding-box readout, and an offline **Download `.glb`** button.

---

## 3. Unified Preview Wrapper (`preview.py`)

`vibe_cading/tools/preview.py` accepts `--format {svg,png,sheet,both,html,glb}`, `--compact` (for `html`/`glb`), `--demo`, `--assembly`, `--explode AXIS=MM`, and `--export PATH.step`:

```bash
python3 vibe_cading/tools/preview.py \
    vibe_cading.mechanical.calibration.profile_calibration_gauge.ProfileCalibrationGauge \
    --format sheet --export tmp/profile_gauge.step
```

---

## 4. Rules & Constraints

Model class files must never carry `if __name__ == "__main__":` viewer blocks or import `ocp_vscode` — both are CI-enforced (`.github/workflows/ci.yml` and `vibe_cading/tools/check_no_main_blocks.py`). See [`vibe/references/viewer-and-demos.md`](../vibe/references/viewer-and-demos.md) for the `demo()` and `assemble()` contracts.
