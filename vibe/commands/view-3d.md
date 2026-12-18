---
description: Render a shaded PNG contact sheet and/or zero-server interactive 3D HTML/GLB preview
argument-hint: <module.path.ClassName> [--params key=value ...] [--demo | --assembly] [--explode AXIS=MM]
---

Generate chat-native visual previews for a vibe-cading model, `--demo`, `--assembly`, or `.step` file — zero IDE, zero local server, and zero browser daemon required. Full guide: [`docs/viewer.md`](../../docs/viewer.md).

**1. Shaded 4-view PNG contact sheet (default chat visual check):**

```bash
python3 vibe_cading/tools/render_png.py $ARGUMENTS --sheet
```

Open the written `tmp/preview/<Name>_sheet.png` directly to inspect gross geometry, orientation, holes, and labels across `iso_ne`, `iso_sw`, `top`, and `front`.

**2. Zero-server interactive 3D HTML viewer & binary `.glb` (click-to-orbit in any browser):**

```bash
python3 vibe_cading/tools/render_3d.py $ARGUMENTS --format both
```

Writes `tmp/preview/<Name>_3d.html` (self-contained WebGL viewer with CAD Z-up orbit/pan/zoom, view presets, wireframe/grid toggles, per-part visibility checkboxes, and an embedded `.glb` download button — opens directly via `file://` with zero CDN calls) and `tmp/preview/<Name>.glb`.

Pass `--export tmp/<name>.step` to either `render_3d.py` or `preview.py` to also export a STEP file (multi-body compound for `--demo` / `--assembly` / multi-target runs). When exporting a printable STEP for the user, confirm the target tolerance profile / filament first per [vibe/INSTRUCTIONS.md](../INSTRUCTIONS.md) ("Exporting Models — Confirm Profile / Filament First").

Never add `if __name__ == "__main__":` viewer blocks or `ocp_vscode` imports to model class files — both are CI-enforced.
