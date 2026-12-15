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
"""
Generic CadQuery model preview exporter.

Exports orthographic SVG previews (top, front, side) of any CadQuery model
class so that agents can read them back and compare against reference drawings
or photos attached to a task.

Usage
-----
    python3 tools/preview.py <module.path.ClassName> [--out DIR] [--params k=v ...]

Arguments
---------
module.path.ClassName
    Dotted import path to the model class, relative to ``models/``.
    E.g.  ``rc.servo.sg90.Sg90Servo``

--out DIR
    Directory to write SVG files into.
    Defaults to ``tmp/preview/`` in the repo root.

--params key=value ...
    Optional constructor keyword arguments (all cast to float).
    E.g.  ``--params body_width=23.0 collar_r=6.5``

Output
------
Prints one ``WROTE <path>`` line per file.  Three SVGs are produced:

    <ClassName>_top.svg    -- plan view (looking down Z)
    <ClassName>_front.svg  -- front elevation (looking along -Y)
    <ClassName>_side.svg   -- side elevation (looking along -X)

Agent usage
-----------
After running this tool, call ``read_file`` on each printed SVG path.
SVG is plain XML: path coordinates are in mm-scale model space.  The
``viewBox`` attribute is set to show the full model without clipping, and
edge ``<path>`` elements let you cross-check geometry against annotated
dimensions in an attached reference image.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path
from typing import Any

import cadquery as cq

REPO_ROOT  = Path(__file__).resolve().parent.parent.parent

# vibe_cading/tools/model_loader.py owns sys.path management — see its module
# docstring for the contract.  Add REPO_ROOT here so the
# ``from vibe_cading.tools.model_loader import …`` line below resolves.
sys.path.insert(0, str(REPO_ROOT))
from vibe_cading.tools.model_loader import (  # noqa: E402
    NAMED_VIEWS,
    expand_views,
    instantiate,
    load_target_pieces,
    parse_params,
    pieces_to_workplane,
    resolve_solid,
)
from vibe_cading.tools.step_primitives import as_shape  # noqa: E402

# Default views used when --views is not specified.
DEFAULT_VIEWS: list[str] = ["top", "front", "left"]


def _fix_svg_viewport(svg_path: Path) -> None:
    """Post-process a CadQuery SVG to add a ``viewBox`` that prevents
    geometry from being clipped by the fixed-size canvas.

    CadQuery's SVG exporter sets ``width``/``height`` but omits ``viewBox``.
    When the affine transform places model geometry outside the pixel canvas
    (common for tall or wide models), those edges are silently clipped.  This
    function computes the actual pixel bounding box of all path data and patches
    the ``<svg>`` element so every edge is visible.
    """
    text = svg_path.read_text(encoding="utf-8")

    # CadQuery writes exactly one <g transform="scale(sx,sy) translate(tx,ty)">
    m = re.search(
        r'transform="scale\(([^,]+),\s*([^)]+)\)\s+translate\(([^,]+),\s*([^)]+)\)"',
        text,
    )
    if not m:
        return

    sx = float(m.group(1))
    sy = float(m.group(2))   # negative → y-axis flip
    tx = float(m.group(3))
    ty = float(m.group(4))

    # Walk all coordinate pairs inside d="..." path attributes.
    path_data = " ".join(re.findall(r'd="([^"]+)"', text))
    pxs: list[float] = []
    pys: list[float] = []
    for xs, ys in re.findall(r"(-?[\d.]+),(-?[\d.]+)", path_data):
        pxs.append(sx * (float(xs) + tx))
        pys.append(sy * (float(ys) + ty))

    if not pxs:
        return

    pad = 10  # pixel padding around content
    vb_x = min(pxs) - pad
    vb_y = min(pys) - pad
    vb_w = max(pxs) - min(pxs) + 2 * pad
    vb_h = max(pys) - min(pys) + 2 * pad

    # Patch width, height, and insert viewBox on the <svg> element.
    text = re.sub(r'width="[^"]+"',  f'width="{vb_w:.0f}"',  text, count=1)
    text = re.sub(r'height="[^"]+"', f'height="{vb_h:.0f}"', text, count=1)
    text = re.sub(
        r"(<svg(?=\s))",
        rf'\1 viewBox="{vb_x:.1f} {vb_y:.1f} {vb_w:.1f} {vb_h:.1f}"',
        text,
        count=1,
    )
    svg_path.write_text(text, encoding="utf-8")


# Coordinate precision for path data, in decimal places.  3 dp at mm scale is
# 1-micron resolution — finer than any FDM / resin process this project targets,
# so it is below the visual and manufacturing-relevant threshold.  CadQuery emits
# full 15-digit float repr (e.g. ``24.65397582806252``), which is pure byte-waste:
# it inflates the file 5-10x and produces noisy, unblameable diffs with no visual
# benefit.  Rounding to 3 dp is a "same picture, fewer digits" transform.
_COORD_DP = 3


def _round_svg_coords(svg_path: Path) -> None:
    """Round path-coordinate tokens inside ``d="..."`` attributes to
    ``_COORD_DP`` decimal places.

    This is a *pure text transform* over the already-emitted SVG — it never
    touches CadQuery geometry, the projection direction, the set of edges, or
    the hidden-line layer.  It only shortens the decimal representation of
    coordinates that CadQuery wrote at full float precision.

    Scope is deliberately narrow:

    * Only the numeric tokens *inside* ``d="..."`` are rewritten.  The
      ``transform="scale(...) translate(...)"`` matrix coefficients and the
      ``viewBox`` / ``width`` / ``height`` attributes are left at their original
      precision, so the projection and framing are bit-for-bit unchanged.
    * Integers and tokens already at or below ``_COORD_DP`` are left unchanged
      (rounding ``2.86`` to 3 dp yields ``2.86``, not ``2.860``).
    * Negative numbers are handled.  CadQuery *does* emit scientific-notation
      tokens for near-zero coordinates (e.g. ``1.2543356667477765e-15``); the
      regex matches and rounds only the *mantissa* (``-> 1.254e-15``), leaving
      the ``e`` exponent intact.  This is harmless: such values are
      sub-femtometre (effectively zero), the exponent is preserved, and the
      token stays a valid float — no edge position shifts and no exponent form
      is introduced or mangled.  A bare ``.5`` (no integer part) would be
      skipped, but CadQuery's path emitter always writes a leading zero.
    """
    text = svg_path.read_text(encoding="utf-8")

    # Plain decimal token: optional sign, integer part, decimal point, fraction.
    # Anchored to require a '.' so bare integers (no fractional digits) are skipped.
    decimal_re = re.compile(r"-?\d+\.\d+")

    def _round_token(match: re.Match[str]) -> str:
        # ``f"{x:.3f}"`` then strip trailing zeros / dot so 2.860 → 2.86 and
        # 5.000 → 5, keeping diffs minimal and matching CadQuery's own style.
        rounded = f"{float(match.group(0)):.{_COORD_DP}f}"
        if "." in rounded:
            rounded = rounded.rstrip("0").rstrip(".")
        return rounded

    def _round_d_attr(d_match: re.Match[str]) -> str:
        body = decimal_re.sub(_round_token, d_match.group(1))
        return f'd="{body}"'

    text = re.sub(r'd="([^"]*)"', _round_d_attr, text)
    svg_path.write_text(text, encoding="utf-8")


def _annotate_svg(svg_path: Path, shape: cq.Shape, name: str, view_name: str) -> None:
    """Append an opt-in extent footer label to *svg_path* (never used for contracts)."""
    text = svg_path.read_text(encoding="utf-8")
    m = re.search(r'viewBox="([^"]+)"', text)
    if not m:
        return
    vb_x, vb_y, vb_w, vb_h = (float(tok) for tok in m.group(1).split())
    bb = shape.BoundingBox()
    footer = f"{name} · {view_name} · {bb.xlen:.2f} x {bb.ylen:.2f} x {bb.zlen:.2f} mm"
    font_size = max(8.0, min(14.0, vb_w * 0.032))
    extra_h = font_size * 1.9
    new_vb_h = vb_h + extra_h
    text_x = vb_x + vb_w / 2.0
    text_y = vb_y + vb_h + font_size * 1.1

    text = re.sub(r'viewBox="[^"]+"', f'viewBox="{vb_x:.1f} {vb_y:.1f} {vb_w:.1f} {new_vb_h:.1f}"', text, count=1)
    text = re.sub(r'height="[^"]+"', f'height="{new_vb_h:.0f}"', text, count=1)
    label_group = (
        f'<g class="vibe-annotation">'
        f'<text x="{text_x:.1f}" y="{text_y:.1f}" text-anchor="middle" '
        f'font-family="sans-serif" font-size="{font_size:.1f}" fill="#334155">'
        f'{html.escape(footer)}</text></g>'
    )
    text = text.replace("</svg>", f"{label_group}\n</svg>")
    svg_path.write_text(text, encoding="utf-8")


def export_previews_for_solid(
    solid_or_shape: Any,
    name: str,
    out_dir: Path,
    views: list[str] | None = None,
    *,
    quiet: bool = False,
    annotate: bool = False,
) -> list[Path]:
    """Write one orthographic hidden-line SVG per requested view for an already-built solid.

    When ``annotate=False`` (the default used by visual-contract checks), the
    output bytes match the un-annotated exporter identically.
    """
    requested = expand_views(views, DEFAULT_VIEWS)
    shape = as_shape(solid_or_shape, label=name)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for view_name in requested:
        proj_dir = NAMED_VIEWS[view_name]
        svg_path = out_dir / f"{name}_{view_name}.svg"
        cq.exporters.export(
            shape,
            str(svg_path),
            cq.exporters.ExportTypes.SVG,
            opt={
                "projectionDir": proj_dir,
                "showAxes": False,
                "strokeWidth": 0.25,
                "width": 400,
                "height": 400,
            },
        )
        _fix_svg_viewport(svg_path)
        # Round path coords AFTER viewBox computation so the framing is derived
        # from full-precision data and only the on-disk text is shortened.
        _round_svg_coords(svg_path)
        if annotate:
            _annotate_svg(svg_path, shape, name, view_name)
        written.append(svg_path)
        if not quiet:
            print(f"WROTE {svg_path}")

    return written


def export_previews(
    model_path: str,
    out_dir: Path,
    params: dict[str, any] | None = None,
    views: list[str] | None = None,
    quiet: bool = False,
    *,
    annotate: bool = False,
) -> list[Path]:
    """Build *model_path* and write one SVG per view to *out_dir*.

    Parameters
    ----------
    model_path:
        Dotted module + class name, e.g.
        ``"rc.servo.sg90.Sg90Servo"``.
    out_dir:
        Output directory (created if it does not exist).
    params:
        Optional keyword arguments forwarded to the class constructor.
    views:
        List of view names to export.  Each name must be a key in
        ``NAMED_VIEWS``.  Defaults to ``DEFAULT_VIEWS`` when omitted.
        Pass ``["all"]`` as a shortcut to export every named view.
    quiet:
        When ``True``, suppress the per-file ``WROTE <path>`` stdout line.
        Programmatic callers that regenerate into a temp dir (e.g. the
        visual-contract freshness check) pass ``quiet=True`` to keep their
        output clean; the CLI leaves it ``False`` so ``preview.py`` still
        reports each file it wrote.
    annotate:
        When ``True``, add a bounding-box extent footer below each SVG.

    Returns
    -------
    list[Path]
        Paths of the written SVG files (one per view).
    """
    class_name = model_path.rsplit(".", 1)[-1]
    instance = instantiate(model_path, params)
    solid = resolve_solid(instance, missing="raise")
    return export_previews_for_solid(
        solid, class_name, out_dir, views=views, quiet=quiet, annotate=annotate
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export orthographic SVG or shaded PNG previews of a CadQuery model, assembly, or STEP file.",
    )
    parser.add_argument(
        "model",
        nargs="?",
        help=(
            "Dotted module.ClassName path, assembly module (--assembly), or .step file"
        ),
    )
    parser.add_argument(
        "--out",
        default=str(REPO_ROOT / "tmp" / "preview"),
        help="Output directory for preview files (default: tmp/preview/)",
    )
    parser.add_argument(
        "--params",
        nargs="*",
        default=[],
        metavar="key=value",
        help="Optional constructor keyword arguments",
    )
    parser.add_argument(
        "--views",
        nargs="+",
        default=None,
        metavar="VIEW",
        help=(
            "Views to export (default: top front left).  "
            "Use 'all' to export every named view.  "
            "Run --list-views to see all available names."
        ),
    )
    parser.add_argument(
        "--assembly",
        action="store_true",
        help="Treat target as an assembly module exposing assemble()",
    )
    parser.add_argument(
        "--explode",
        default=None,
        metavar="AXIS=MM",
        help="Explode multi-piece targets along X/Y/Z by N mm per piece",
    )
    parser.add_argument(
        "--annotate",
        action="store_true",
        help="Append bounding-box extent dimensions below SVG previews",
    )
    parser.add_argument(
        "--format",
        choices=["svg", "png", "sheet", "both"],
        default="svg",
        help="Output format: svg (default), png, multi-view sheet, or both (svg + sheet)",
    )
    parser.add_argument(
        "--list-views",
        action="store_true",
        help="Print all available view names and exit.",
    )
    args = parser.parse_args()

    if args.list_views:
        print("Available views:")
        for name, (dx, dy, dz) in NAMED_VIEWS.items():
            print(f"  {name:<14}  dir=({dx:+.0f}, {dy:+.0f}, {dz:+.0f})")
        print(f"\nDefault views: {' '.join(DEFAULT_VIEWS)}")
        return

    if not args.model:
        parser.error("the following arguments are required: model")

    params = parse_params(args.params) if args.params else {}
    out_dir = Path(args.out)

    # Preserve exact fast class path for default SVG-only class invocations.
    if args.format == "svg" and not args.assembly and not args.explode and not args.model.lower().endswith((".step", ".stp")):
        export_previews(
            args.model, out_dir, params, views=args.views, annotate=args.annotate
        )
        return

    label, pieces = load_target_pieces(
        args.model, params, assembly=args.assembly, explode=args.explode
    )
    if args.format in ("svg", "both"):
        combined = pieces_to_workplane(pieces)
        export_previews_for_solid(
            combined, label, out_dir, views=args.views, annotate=args.annotate
        )

    if args.format in ("png", "sheet", "both"):
        from vibe_cading.tools.render_png import render_contact_sheet, render_png

        if args.format == "png":
            for v in expand_views(args.views, DEFAULT_VIEWS):
                p = out_dir / f"{label}_{v}.png"
                render_png(pieces, p, view=v)
                print(f"WROTE {p}")
        else:
            sheet_views = (
                expand_views(args.views, DEFAULT_VIEWS) if args.views else None
            )
            p = out_dir / f"{label}_sheet.png"
            render_contact_sheet(pieces, p, views=sheet_views, title=label)
            print(f"WROTE {p}")


if __name__ == "__main__":
    main()
