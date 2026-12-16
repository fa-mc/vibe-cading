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

"""Canonical pure-OCP Hidden-Line-Removal (HLR) SVG renderer.

Single source of truth for named projection views (`NAMED_VIEWS`, `DEFAULT_VIEWS`),
orthographic SVG projection (`render_svg`, `export_svg`), and SVG viewport/coordinate
normalization (`fix_svg_viewport`, `round_svg_coords`). Imports zero CAD/OCCT packages
at module load time.
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from vibe_cading.geometry.solid import Solid

# Canonical projection direction vectors (pointing FROM viewer TOWARD model).
NAMED_VIEWS: dict[str, tuple[float, float, float]] = {
    "top":        ( 0,  0, -1),
    "bottom":     ( 0,  0,  1),
    "front":      ( 0, -1,  0),
    "back":       ( 0,  1,  0),
    "left":       (-1,  0,  0),
    "right":      ( 1,  0,  0),
    "iso_ne":     ( 1, -1, -1),
    "iso_nw":     (-1, -1, -1),
    "iso_se":     ( 1,  1, -1),
    "iso_sw":     (-1,  1, -1),
    "iso_bot_ne": ( 1, -1,  1),
    "iso_bot_nw": (-1, -1,  1),
    "iso_bot_se": ( 1,  1,  1),
    "iso_bot_sw": (-1,  1,  1),
}

DEFAULT_VIEWS: list[str] = ["top", "front", "left"]

_DISCRETIZATION_TOLERANCE = 1e-3
_CURVE_3D_TOLERANCE = 1e-6

_SVG_TEMPLATE = """<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<svg
   xmlns:svg="http://www.w3.org/2000/svg"
   xmlns="http://www.w3.org/2000/svg"
   width="%(width)s"
   height="%(height)s"

>
    <g transform="scale(%(unitScale)s, -%(unitScale)s)   translate(%(xTranslate)s,%(yTranslate)s)" stroke-width="%(strokeWidth)s"  fill="none">
       <!-- hidden lines -->
       <g  stroke="rgb(%(hiddenColor)s)" fill="none" stroke-dasharray="%(strokeWidth)s,%(strokeWidth)s" >
%(hiddenContent)s
       </g>

       <!-- solid lines -->
       <g  stroke="rgb(%(strokeColor)s)" fill="none">
%(visibleContent)s
       </g>
    </g>
    %(axesIndicator)s
</svg>
"""

_PATH_TEMPLATE = '\t\t\t<path d="%s" />\n'

_AXES_TEMPLATE = """<g transform="translate(20,%(textboxY)s)" stroke="rgb(0,0,255)">
        <line x1="30" y1="-30" x2="75" y2="-33" stroke-width="3" stroke="#000000" />
         <text x="80" y="-30" style="stroke:#000000">X </text>

        <line x1="30" y1="-30" x2="30" y2="-75" stroke-width="3" stroke="#000000" />
         <text x="25" y="-85" style="stroke:#000000">Y </text>

        <line x1="30" y1="-30" x2="58" y2="-15" stroke-width="3" stroke="#000000" />
         <text x="65" y="-5" style="stroke:#000000">Z </text>
    </g>"""


def _resolve_projection_dir(
    projection_dir: tuple[float, float, float] | str,
) -> tuple[float, float, float]:
    if isinstance(projection_dir, str):
        if projection_dir not in NAMED_VIEWS:
            raise ValueError(
                f"Unknown view {projection_dir!r}. Available: {list(NAMED_VIEWS.keys())}"
            )
        return NAMED_VIEWS[projection_dir]
    if isinstance(projection_dir, (tuple, list)) and len(projection_dir) == 3:
        dx, dy, dz = (
            float(projection_dir[0]),
            float(projection_dir[1]),
            float(projection_dir[2]),
        )
        if dx == 0.0 and dy == 0.0 and dz == 0.0:
            raise ValueError("projection_dir must be a non-zero vector")
        return (dx, dy, dz)
    raise ValueError(
        f"projection_dir must be a view name or 3-tuple, got {projection_dir!r}"
    )


def fix_svg_viewport(svg_text: str, *, pad: float = 10.0) -> str:
    """Insert a tight ``viewBox`` and matching ``width``/``height`` from path data."""
    m = re.search(
        r'transform="scale\(([^,]+),\s*([^)]+)\)\s+translate\(([^,]+),\s*([^)]+)\)"',
        svg_text,
    )
    if not m:
        return svg_text

    sx = float(m.group(1))
    sy = float(m.group(2))
    tx = float(m.group(3))
    ty = float(m.group(4))

    path_data = " ".join(re.findall(r'd="([^"]+)"', svg_text))
    pxs: list[float] = []
    pys: list[float] = []
    for xs, ys in re.findall(r"(-?[\d.]+),(-?[\d.]+)", path_data):
        pxs.append(sx * (float(xs) + tx))
        pys.append(sy * (float(ys) + ty))

    if not pxs:
        return svg_text

    vb_x = min(pxs) - pad
    vb_y = min(pys) - pad
    vb_w = max(pxs) - min(pxs) + 2.0 * pad
    vb_h = max(pys) - min(pys) + 2.0 * pad

    text = re.sub(r'width="[^"]+"', f'width="{vb_w:.0f}"', svg_text, count=1)
    text = re.sub(r'height="[^"]+"', f'height="{vb_h:.0f}"', text, count=1)
    text = re.sub(
        r"(<svg(?=\s))",
        rf'\1 viewBox="{vb_x:.1f} {vb_y:.1f} {vb_w:.1f} {vb_h:.1f}"',
        text,
        count=1,
    )
    return text


def round_svg_coords(svg_text: str, *, dp: int = 3) -> str:
    """Round path-coordinate decimals inside ``d="..."`` attributes to *dp* places."""
    decimal_re = re.compile(r"-?\d+\.\d+")

    def _round_token(match: re.Match[str]) -> str:
        rounded = f"{float(match.group(0)):.{dp}f}"
        if "." in rounded:
            rounded = rounded.rstrip("0").rstrip(".")
        return rounded

    def _round_d_attr(d_match: re.Match[str]) -> str:
        body = decimal_re.sub(_round_token, d_match.group(1))
        return f'd="{body}"'

    return re.sub(r'd="([^"]*)"', _round_d_attr, svg_text)


def _edge_to_svg_path(occ_edge: object) -> str:
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection

    cs = io.StringIO()
    curve = BRepAdaptor_Curve(occ_edge)
    points = GCPnts_QuasiUniformDeflection(
        curve,
        _DISCRETIZATION_TOLERANCE,
        curve.FirstParameter(),
        curve.LastParameter(),
    )
    if points.IsDone() and points.NbPoints() > 0:
        point_it = (points.Value(i + 1) for i in range(points.NbPoints()))
        p = next(point_it)
        cs.write(f"M{p.X()},{p.Y()} ")
        for p in point_it:
            cs.write(f"L{p.X()},{p.Y()} ")
    return cs.getvalue()


def _collect_paths(occ_shapes: list[object]) -> list[str]:
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedMapOfShape

    paths: list[str] = []
    for shp in occ_shapes:
        edge_map = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(shp, TopAbs_EDGE, edge_map)
        for i in range(1, edge_map.Extent() + 1):
            edge = TopoDS.Edge_s(edge_map.FindKey(i))
            if not BRep_Tool.Degenerated_s(edge):
                paths.append(_edge_to_svg_path(edge))
    return paths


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
) -> str:
    """Render *solid* via pure-OCP HLR projection into an SVG XML string."""
    if solid.is_empty:
        raise ValueError("Cannot render empty Solid to SVG")

    proj_dir = _resolve_projection_dir(projection_dir)

    from OCP.Bnd import Bnd_Box
    from OCP.BRep import BRep_Builder
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepLib import BRepLib
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
    from OCP.TopoDS import TopoDS_Compound

    hlr = HLRBRep_Algo()
    hlr.Add(solid.to_ocp())

    coordinate_system = gp_Ax2(gp_Pnt(), gp_Dir(*proj_dir))
    projector = (
        HLRAlgo_Projector(coordinate_system, float(focus))
        if focus is not None
        else HLRAlgo_Projector(coordinate_system)
    )
    hlr.Projector(projector)
    hlr.Update()
    hlr.Hide()

    hlr_shapes = HLRBRep_HLRToShape(hlr)

    visible: list[object] = []
    for cand in (
        hlr_shapes.VCompound(),
        hlr_shapes.Rg1LineVCompound(),
        hlr_shapes.OutLineVCompound(),
    ):
        if not cand.IsNull():
            visible.append(cand)

    hidden: list[object] = []
    for cand in (
        hlr_shapes.HCompound(),
        hlr_shapes.OutLineHCompound(),
    ):
        if not cand.IsNull():
            hidden.append(cand)

    for el in visible:
        BRepLib.BuildCurves3d_s(el, _CURVE_3D_TOLERANCE)
    for el in hidden:
        BRepLib.BuildCurves3d_s(el, _CURVE_3D_TOLERANCE)

    hidden_paths = _collect_paths(hidden)
    visible_paths = _collect_paths(visible)

    hlr_compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(hlr_compound)
    for el in hidden + visible:
        builder.Add(hlr_compound, el)

    bnd_box = Bnd_Box()
    BRepBndLib.AddOptimal_s(hlr_compound, bnd_box)
    if bnd_box.IsVoid():
        raise ValueError("Projected SVG bounding box is degenerate/empty")
    xmin, ymin, _zmin, xmax, ymax, _zmax = bnd_box.Get()
    xlen = xmax - xmin
    ylen = ymax - ymin
    if xlen <= 0.0 and ylen <= 0.0:
        raise ValueError("Projected SVG bounding box is degenerate/empty")

    w = float(width)
    h = float(height)
    bb_scale = 0.75
    scales = []
    if xlen > 0.0:
        scales.append(w / xlen * bb_scale)
    if ylen > 0.0:
        scales.append(h / ylen * bb_scale)
    unit_scale = min(scales)

    x_translate = (0.0 - xmin) + float(margin_left) / unit_scale
    y_translate = (0.0 - ymax) - float(margin_top) / unit_scale

    sw = float(stroke_width)
    if sw == -1.0:
        sw = 1.0 / unit_scale

    hidden_content = ""
    if show_hidden:
        for p in hidden_paths:
            hidden_content += _PATH_TEMPLATE % p

    visible_content = ""
    for p in visible_paths:
        visible_content += _PATH_TEMPLATE % p

    axes_indicator = (
        _AXES_TEMPLATE % {"textboxY": str(h - 30.0)} if show_axes else ""
    )

    svg_text = _SVG_TEMPLATE % {
        "unitScale": str(unit_scale),
        "strokeWidth": str(sw),
        "strokeColor": ",".join(str(int(c)) for c in stroke_color),
        "hiddenColor": ",".join(str(int(c)) for c in hidden_color),
        "hiddenContent": hidden_content,
        "visibleContent": visible_content,
        "xTranslate": str(x_translate),
        "yTranslate": str(y_translate),
        "width": str(w),
        "height": str(h),
        "axesIndicator": axes_indicator,
    }

    if fix_viewport:
        svg_text = fix_svg_viewport(svg_text, pad=10.0)
    if round_dp is not None:
        svg_text = round_svg_coords(svg_text, dp=round_dp)
    return svg_text


def export_svg(
    solid: Solid,
    path: str | Path,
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
) -> Path:
    """Render *solid* and write an HLR SVG file to *path*, creating parent dirs."""
    svg_text = render_svg(
        solid,
        projection_dir=projection_dir,
        show_hidden=show_hidden,
        fix_viewport=fix_viewport,
        round_dp=round_dp,
        width=width,
        height=height,
        margin_left=margin_left,
        margin_top=margin_top,
        stroke_width=stroke_width,
        stroke_color=stroke_color,
        hidden_color=hidden_color,
        show_axes=show_axes,
        focus=focus,
    )
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg_text, encoding="utf-8")
    return out
