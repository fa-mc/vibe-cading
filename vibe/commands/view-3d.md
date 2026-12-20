---
description: Render an on-demand shaded PNG contact sheet and/or zero-server interactive 3D HTML/GLB preview
argument-hint: <module.path.ClassName> [--params key=value ...] [--demo | --assembly] [--explode AXIS=MM]
---

Generate on-demand chat-native visual previews for a vibe-cading model, `--demo`, `--assembly`, or `.step` file — zero IDE, zero local server, and zero browser daemon required. Full guide: [`docs/viewer.md`](../../docs/viewer.md).

**1. Zero-server interactive 3D HTML viewer & binary `.glb` (works without VTK):**

```bash
python3 vibe_cading/tools/render_3d.py $ARGUMENTS --format both
```

Writes `tmp/preview/<Name>_3d.html` (self-contained WebGL viewer opening directly via `file://`, zero CDN calls, CAD Z-up orbit/pan/zoom, part toggles, `.glb` download) and `tmp/preview/<Name>.glb`.

**2. Shaded 4-view PNG contact sheet (optional, requires VTK / CadQuery):**

```bash
python3 vibe_cading/tools/render_png.py $ARGUMENTS --sheet
```

Writes `tmp/preview/<Name>_sheet.png` across `iso_ne`, `iso_sw`, `top`, and `front`.

Pass `--export tmp/<name>.step` to either `render_3d.py` or `preview.py` to also export a STEP file (defaults to the active tolerance profile — report the profile used in the summary).

Never add `if __name__ == "__main__":` viewer blocks or `ocp_vscode` imports to model class files — both are CI-enforced.
