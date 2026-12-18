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
Generic vibe-cading model preview exporter.

Exports orthographic SVG previews (top, front, side) of any vibe-cading model
class (using pure-OCP HLR rendering) so that agents can read them back and
compare against reference drawings or photos attached to a task.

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

REPO_ROOT  = Path(__file__).resolve().parent.parent.parent

# vibe_cading/tools/model_loader.py owns sys.path management — see its module
# docstring for the contract.  Add REPO_ROOT here so the
# ``from vibe_cading.tools.model_loader import …`` line below resolves.
sys.path.insert(0, str(REPO_ROOT))
from vibe_cading.geometry import Solid  # noqa: E402
from vibe_cading.geometry.svg import (  # noqa: E402
    DEFAULT_VIEWS,
    NAMED_VIEWS,
    fix_svg_viewport,
    round_svg_coords,
)
from vibe_cading.tools.model_loader import (  # noqa: E402
    expand_views,
    export_pieces_step,
    instantiate,
    load_target_pieces,
    parse_params,
    pieces_to_solid,
    resolve_solid,
)
from vibe_cading.tools.step_primitives import as_solid  # noqa: E402


def _fix_svg_viewport(svg_path: Path) -> None:
    """Post-process an SVG file in place to insert a fitted ``viewBox``."""
    text = svg_path.read_text(encoding="utf-8")
    svg_path.write_text(fix_svg_viewport(text, pad=10.0), encoding="utf-8")


_COORD_DP = 3


def _round_svg_coords(svg_path: Path) -> None:
    """Round path-coordinate decimals inside ``d="..."`` attributes in place."""
    text = svg_path.read_text(encoding="utf-8")
    svg_path.write_text(round_svg_coords(text, dp=_COORD_DP), encoding="utf-8")


def _annotate_svg(svg_path: Path, solid: Solid, name: str, view_name: str) -> None:
    """Append an opt-in extent footer label to *svg_path* (never used for contracts)."""
    text = svg_path.read_text(encoding="utf-8")
    m = re.search(r'viewBox="([^"]+)"', text)
    if not m:
        return
    vb_x, vb_y, vb_w, vb_h = (float(tok) for tok in m.group(1).split())
    bb = solid.bounding_box()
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
    solid = as_solid(solid_or_shape, label=name)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for view_name in requested:
        proj_dir = NAMED_VIEWS[view_name]
        svg_path = out_dir / f"{name}_{view_name}.svg"
        solid.export_svg(
            svg_path,
            proj_dir,
            stroke_width=0.25,
            width=400,
            height=400,
        )
        if annotate:
            _annotate_svg(svg_path, solid, name, view_name)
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
        description="Export orthographic SVG or shaded PNG previews of a vibe-cading model, assembly, or STEP file.",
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--assembly",
        action="store_true",
        help="Treat target as an assembly module exposing assemble()",
    )
    mode.add_argument(
        "--demo",
        action="store_true",
        help="Invoke ClassName.demo(**params) on the target class",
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
        choices=["svg", "png", "sheet", "both", "html", "glb"],
        default="svg",
        help=(
            "Output format: svg (default), png, multi-view sheet, both "
            "(svg + sheet), html (zero-server 3D WebGL viewer), or glb "
            "(binary glTF 2.0)"
        ),
    )
    parser.add_argument(
        "--export",
        default=None,
        metavar="PATH",
        help="Also export target as a STEP file (multi-body compound for assemblies/demos)",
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
    if (
        args.format == "svg"
        and not args.assembly
        and not args.demo
        and not args.explode
        and not args.export
        and not args.model.lower().endswith((".step", ".stp"))
    ):
        export_previews(
            args.model, out_dir, params, views=args.views, annotate=args.annotate
        )
        return

    label, pieces = load_target_pieces(
        args.model,
        params,
        assembly=args.assembly,
        demo=args.demo,
        explode=args.explode,
    )
    if args.format in ("svg", "both"):
        combined = pieces_to_solid(pieces)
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

    if args.format in ("html", "glb"):
        from vibe_cading.tools.render_3d import export_glb, render_html

        if args.format == "html":
            p = out_dir / f"{label}_3d.html"
            render_html(pieces, p, title=label)
            print(f"WROTE {p}")
        else:
            p = out_dir / f"{label}.glb"
            export_glb(pieces, p)
            print(f"WROTE {p}")

    if args.export:
        step_path = export_pieces_step(pieces, args.export)
        print(f"WROTE {step_path}")


if __name__ == "__main__":
    main()
