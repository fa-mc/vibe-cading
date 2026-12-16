# This file is part of vibe-cading.
#
# vibe-cading is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# vibe-cading is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

#!/usr/bin/env python3
"""Headless VTK Phong-shaded PNG and multi-view contact-sheet renderer.

Uses VTK (bundled with CadQuery) with offscreen rendering so it requires no
GPU, no X display server, and no external dependencies.

Note: This module deliberately defines **no public classes** so AST crawlers
(``engine_api.json``) never catalog CLI internals as CAD model classes.

Usage::

    python3 vibe_cading/tools/render_png.py vibe_cading.lego.technic_beam.LegoTechnicBeam --sheet
    python3 vibe_cading/tools/render_png.py --assembly vibe_cading.lego_adapters.servos.sg90.servo_mount --explode Z=15 --sheet
"""

from __future__ import annotations

import argparse
import ctypes.util
import math
import os
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from vibe_cading.tools.model_loader import (  # noqa: E402
    NAMED_VIEWS,
    expand_views,
    load_target_pieces,
    parse_params,
)

DEFAULT_SHEET_VIEWS: list[str] = ["iso_ne", "iso_sw", "top", "front"]

_NAMED_RGB: dict[str, tuple[float, float, float]] = {
    "royalblue": (0.255, 0.412, 0.882),
    "blue": (0.26, 0.52, 0.96),
    "red": (0.86, 0.16, 0.14),
    "green": (0.30, 0.70, 0.42),
    "seagreen": (0.180, 0.545, 0.341),
    "orange": (0.95, 0.55, 0.15),
    "amber": (0.96, 0.64, 0.20),
    "gold": (0.95, 0.78, 0.15),
    "purple": (0.56, 0.45, 0.88),
    "mediumpurple": (0.576, 0.439, 0.859),
    "tomato": (0.95, 0.39, 0.28),
    "coral": (0.95, 0.50, 0.31),
    "steelblue": (0.275, 0.510, 0.706),
    "khaki": (0.85, 0.80, 0.48),
    "gray": (0.55, 0.55, 0.58),
    "grey": (0.55, 0.55, 0.58),
    "silver": (0.75, 0.76, 0.78),
    "dimgray": (0.41, 0.41, 0.44),
    "black": (0.12, 0.12, 0.14),
    "white": (0.94, 0.94, 0.95),
    "yellow": (0.95, 0.85, 0.20),
    "cyan": (0.15, 0.75, 0.85),
}


def _import_vtk():
    """Import ``vtk`` lazily and raise an actionable error if unavailable."""
    try:
        import vtk
    except ImportError as exc:
        raise ImportError(
            "vtk is required for shaded PNG rendering; install vtk or the cadquery "
            "environment to use render_png."
        ) from exc
    return vtk


def resolve_color(color: Any) -> tuple[float, float, float]:
    """Convert an RGB tuple, ``#RRGGBB`` hex string, or CSS color name to ``(r, g, b)``."""
    if isinstance(color, (tuple, list)) and len(color) == 3:
        return (float(color[0]), float(color[1]), float(color[2]))
    if isinstance(color, str):
        key = color.strip().lower()
        if key in _NAMED_RGB:
            return _NAMED_RGB[key]
        if key.startswith("#") and len(key) == 7:
            return (
                int(key[1:3], 16) / 255.0,
                int(key[3:5], 16) / 255.0,
                int(key[5:7], 16) / 255.0,
            )
        try:
            vtk = _import_vtk()

            nc = vtk.vtkNamedColors()
            if nc.ColorExists(key):
                rgb = nc.GetColor3d(key)
                return (float(rgb[0]), float(rgb[1]), float(rgb[2]))
        except Exception:
            pass
    return _NAMED_RGB["blue"]


def _build_polydata_normals(solid_or_shape: Any):
    """Tessellate a Solid or backend shape once into a ``vtkPolyDataNormals`` filter."""
    vtk = _import_vtk()
    from vibe_cading.tools.step_primitives import as_solid

    solid = as_solid(solid_or_shape)

    verts, tris = solid.tessellate(0.02, 0.2)
    points = vtk.vtkPoints()
    points.SetNumberOfPoints(len(verts))
    for i, (vx, vy, vz) in enumerate(verts):
        points.SetPoint(i, vx, vy, vz)
    polys = vtk.vtkCellArray()
    for a, b, c in tris:
        polys.InsertNextCell(3)
        polys.InsertCellPoint(a)
        polys.InsertCellPoint(b)
        polys.InsertCellPoint(c)
    pd = vtk.vtkPolyData()
    pd.SetPoints(points)
    pd.SetPolys(polys)

    # Recompute consistent outward normals so concave parts shade cleanly.
    nrm = vtk.vtkPolyDataNormals()
    nrm.SetInputData(pd)
    nrm.ConsistencyOn()
    nrm.AutoOrientNormalsOn()
    nrm.SetFeatureAngle(45)
    nrm.Update()
    return nrm


def _actor_from_normals(nrm, rgb: tuple[float, float, float]):
    vtk = _import_vtk()

    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(nrm.GetOutputPort())
    mapper.ScalarVisibilityOff()
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    prop = actor.GetProperty()
    prop.SetColor(*rgb)
    prop.SetAmbient(0.32)
    prop.SetDiffuse(0.74)
    prop.SetSpecular(0.12)
    prop.SetSpecularPower(20)
    prop.SetInterpolationToPhong()
    return actor


def make_actor(workplane_or_shape: Any, rgb: tuple[float, float, float]):
    """Build a Phong-shaded VTK actor from a Solid or native shape."""
    return _actor_from_normals(_build_polydata_normals(workplane_or_shape), rgb)


def _normalize_pieces(pieces: list[tuple[Any, ...]]) -> list[tuple[Any, tuple[float, float, float]]]:
    """Accept ``(solid, color)`` or ``(solid, name, color)`` tuples."""
    out: list[tuple[Any, tuple[float, float, float]]] = []
    for item in pieces:
        if len(item) == 2:
            solid, color = item
        elif len(item) == 3:
            solid, _name, color = item
        else:
            raise ValueError(f"Piece tuple must have length 2 or 3, got {len(item)}")
        out.append((solid, resolve_color(color)))
    return out


def _configure_camera_and_lights(
    ren,
    *,
    view: str | None = "iso_ne",
    azimuth: float | None = None,
    elevation: float | None = None,
    zoom: float = 1.02,
) -> None:
    vtk = _import_vtk()

    ren.ResetCamera()
    cam = ren.GetActiveCamera()

    if azimuth is not None or elevation is not None:
        if azimuth is not None:
            cam.Azimuth(float(azimuth))
        if elevation is not None:
            cam.Elevation(float(elevation))
    else:
        vname = view or "iso_ne"
        if vname not in NAMED_VIEWS:
            raise ValueError(
                f"Unknown view {vname!r}. Available: {list(NAMED_VIEWS.keys())}"
            )
        dx, dy, dz = NAMED_VIEWS[vname]
        mag = math.sqrt(dx * dx + dy * dy + dz * dz)
        ux, uy, uz = dx / mag, dy / mag, dz / mag
        fx, fy, fz = cam.GetFocalPoint()
        dist = cam.GetDistance() or 100.0
        cam.SetPosition(fx - ux * dist, fy - uy * dist, fz - uz * dist)
        if abs(ux) < 1e-6 and abs(uy) < 1e-6:
            cam.SetViewUp(0.0, 1.0, 0.0)
        else:
            cam.SetViewUp(0.0, 0.0, 1.0)

    ren.ResetCamera()
    cam.Zoom(zoom)
    ren.ResetCameraClippingRange()

    ren.AutomaticLightCreationOff()
    for position, intensity in [((-1, 1, 2), 0.9), ((1, -0.5, 0.5), 0.4)]:
        light = vtk.vtkLight()
        light.SetPosition(*position)
        light.SetIntensity(intensity)
        light.SetLightTypeToCameraLight()
        ren.AddLight(light)


def _ensure_gl_backend() -> None:
    """Fail cleanly when no headless/X11 OpenGL library is present on Linux."""
    if not sys.platform.startswith("linux"):
        return
    if (
        os.environ.get("DISPLAY")
        or ctypes.util.find_library("OSMesa")
        or ctypes.util.find_library("EGL")
    ):
        return
    raise RuntimeError(
        "Headless VTK rendering on Linux requires DISPLAY (X11/Xvfb), "
        "OSMesa (libosmesa6), or EGL (libegl1)."
    )


def _write_render_window(rw, out_png: Path, *, transparent: bool) -> None:
    vtk = _import_vtk()

    rw.Render()
    w2i = vtk.vtkWindowToImageFilter()
    w2i.SetInput(rw)
    w2i.SetInputBufferTypeToRGBA() if transparent else w2i.SetInputBufferTypeToRGB()
    w2i.ReadFrontBufferOff()
    w2i.Update()

    out_png.parent.mkdir(parents=True, exist_ok=True)
    writer = vtk.vtkPNGWriter()
    writer.SetFileName(str(out_png))
    writer.SetInputConnection(w2i.GetOutputPort())
    writer.Write()


def crop_to_content(png_path: Path, pad: int = 14) -> None:
    """Crop transparent margins to the content bbox (no-op if Pillow is absent)."""
    try:
        from PIL import Image
    except ImportError:
        return
    im = Image.open(png_path)
    bbox = im.getbbox()
    if bbox:
        left, top, right, bottom = bbox
        im.crop((
            max(0, left - pad), max(0, top - pad),
            min(im.width, right + pad), min(im.height, bottom + pad),
        )).save(png_path)


def render_png(
    pieces: list[tuple[Any, ...]],
    out_png: Path,
    *,
    view: str | None = "iso_ne",
    azimuth: float | None = None,
    elevation: float | None = None,
    size: tuple[int, int] = (800, 800),
    zoom: float = 1.02,
    transparent: bool = False,
    crop: bool = True,
) -> Path:
    """Render one or more colored CAD pieces to a shaded PNG."""
    vtk = _import_vtk()

    norm_pieces = _normalize_pieces(pieces)
    ren = vtk.vtkRenderer()
    if transparent:
        ren.SetBackground(1.0, 1.0, 1.0)
    else:
        ren.SetBackground(0.97, 0.97, 0.98)

    for solid, rgb in norm_pieces:
        ren.AddActor(make_actor(solid, rgb))

    _ensure_gl_backend()
    rw = vtk.vtkRenderWindow()
    rw.SetOffScreenRendering(1)
    if transparent:
        rw.SetAlphaBitPlanes(1)
    rw.SetMultiSamples(8)
    rw.AddRenderer(ren)
    rw.SetSize(int(size[0]), int(size[1]))

    _configure_camera_and_lights(
        ren, view=view, azimuth=azimuth, elevation=elevation, zoom=zoom
    )

    out_png = Path(out_png)
    _write_render_window(rw, out_png, transparent=transparent)
    if transparent and crop:
        crop_to_content(out_png)
    return out_png


def render_contact_sheet(
    pieces: list[tuple[Any, ...]],
    out_png: Path,
    *,
    views: list[str] | None = None,
    cell_size: int = 480,
    title: str | None = None,
    zoom: float = 1.02,
) -> Path:
    """Render a multi-view shaded contact sheet into one PNG without Pillow."""
    vtk = _import_vtk()

    view_list = expand_views(views, DEFAULT_SHEET_VIEWS)

    norm_pieces = _normalize_pieces(pieces)
    cached = [(_build_polydata_normals(solid), rgb) for solid, rgb in norm_pieces]

    n = len(view_list)
    cols = 1 if n == 1 else (2 if n <= 4 else 3)
    rows = math.ceil(n / cols)

    _ensure_gl_backend()
    rw = vtk.vtkRenderWindow()
    rw.SetOffScreenRendering(1)
    rw.SetMultiSamples(8)
    rw.SetSize(cols * int(cell_size), rows * int(cell_size))

    for idx, view_name in enumerate(view_list):
        r = idx // cols
        c = idx % cols
        x0 = c / cols
        x1 = (c + 1) / cols
        y1 = 1.0 - r / rows
        y0 = 1.0 - (r + 1) / rows

        ren = vtk.vtkRenderer()
        ren.SetViewport(x0, y0, x1, y1)
        # Alternate subtly across cells so viewport boundaries remain clear.
        shade = 0.965 if (r + c) % 2 == 0 else 0.945
        ren.SetBackground(shade, shade, shade + 0.01)

        for nrm, rgb in cached:
            ren.AddActor(_actor_from_normals(nrm, rgb))

        _configure_camera_and_lights(ren, view=view_name, zoom=zoom)

        label = f"{title}  [{view_name}]" if (idx == 0 and title) else view_name
        txt = vtk.vtkTextActor()
        txt.SetInput(label)
        tprop = txt.GetTextProperty()
        tprop.SetFontSize(max(14, int(cell_size * 0.042)))
        tprop.SetColor(0.18, 0.20, 0.24)
        tprop.SetBold(True)
        txt.SetPosition(12, 10)
        ren.AddViewProp(txt)

        rw.AddRenderer(ren)

    out_png = Path(out_png)
    _write_render_window(rw, out_png, transparent=False)
    return out_png


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render shaded PNGs or multi-view contact sheets of a vibe-cading model, assembly, or STEP file.",
    )
    parser.add_argument("target", help="Dotted module.ClassName, assembly module, or .step file")
    parser.add_argument("--params", nargs="*", default=[], metavar="key=value",
                        help="Optional constructor keyword arguments")
    parser.add_argument("--assembly", action="store_true",
                        help="Treat target as an assembly module exposing assemble()")
    parser.add_argument("--explode", default=None, metavar="AXIS=MM",
                        help="Explode multi-piece targets along X/Y/Z by N mm per piece")
    parser.add_argument("--out", default=str(REPO_ROOT / "tmp" / "preview"),
                        help="Output directory (default: tmp/preview/)")
    parser.add_argument("--views", nargs="+", default=None, metavar="VIEW",
                        help="Views to render (default: iso_ne for single PNG; iso_ne iso_sw top front for --sheet)")
    parser.add_argument("--sheet", action="store_true",
                        help="Combine requested views into a single multi-view contact sheet PNG")
    parser.add_argument("--size", type=int, default=None,
                        help="Image width/height (default: 800 for single PNGs, 480 per cell for --sheet)")
    parser.add_argument("--transparent", action="store_true",
                        help="Transparent RGBA background (single PNGs only)")
    args = parser.parse_args(argv)

    params = parse_params(args.params) if args.params else {}
    label, pieces = load_target_pieces(
        args.target, params, assembly=args.assembly, explode=args.explode
    )
    out_dir = Path(args.out)

    if args.sheet:
        out_path = out_dir / f"{label}_sheet.png"
        cell = args.size if args.size is not None else 480
        render_contact_sheet(pieces, out_path, views=args.views, cell_size=cell, title=label)
        print(f"WROTE {out_path}")
        return 0

    views = expand_views(args.views, ["iso_ne"])
    img_size = args.size if args.size is not None else 800
    for v in views:
        out_path = out_dir / f"{label}_{v}.png"
        render_png(
            pieces,
            out_path,
            view=v,
            size=(img_size, img_size),
            transparent=args.transparent,
        )
        print(f"WROTE {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
