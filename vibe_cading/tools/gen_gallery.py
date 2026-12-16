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

"""Regenerate the README sample-gallery assets under ``assets/``.

For each gallery model this renders a shaded PNG thumbnail (VTK offscreen, at the
canonical three-quarter view — ~30 deg azimuth, per-part elevation) and exports an
interactive STL (``cq.exporters``) that GitHub's native 3D viewer can rotate. The
README wraps each ``sample-<name>.png`` thumbnail in a link to ``sample-<name>.stl``.

**These assets are decorative and regenerate-on-demand.** VTK/OCCT tessellation is
host-dependent, so they are NOT byte-reproducible across machines (same class of
drift as ``cq.Workplane.text()`` glyphs). Do **not** register them in
``visual_contracts.toml`` / the CI visual-contract freshness gate — that gate is for
the byte-reproducible orthographic SVGs only; pointing it at these would false-fail.

The renderer uses VTK, which ships with CadQuery, so this tool adds no extra runtime
dependency. The optional content-crop uses Pillow if importable and is skipped
otherwise. The canonical ~30 deg view is research-backed: oblique three-quarter
views are recognised best, whereas a front-on view flattens rotationally-symmetric
parts (e.g. the gear).

Usage::

    python3 vibe_cading/tools/gen_gallery.py                  # overwrite assets/
    python3 vibe_cading/tools/gen_gallery.py --out-dir tmp/g  # render elsewhere
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from vibe_cading.tools.render_png import render_png as _vtk_render_png  # noqa: E402

# Shared canonical three-quarter azimuth for every thumbnail.
AZIMUTH = -30.0

# Per-piece RGB (0..1). Two-part models use a second colour for the second piece.
_BLUE = (0.26, 0.52, 0.96)
_RED = (0.86, 0.16, 0.14)
_GREEN = (0.30, 0.70, 0.42)
_ORANGE = (0.95, 0.55, 0.15)
_PURPLE = (0.56, 0.45, 0.88)
_AMBER = (0.96, 0.64, 0.20)


def _render_png(pieces: list, elevation: float, out_png: Path, zoom: float = 1.02) -> None:
    """Delegate transparent thumbnail rendering to ``tools.render_png``."""
    _vtk_render_png(
        pieces,
        out_png,
        azimuth=AZIMUTH,
        elevation=elevation,
        size=(1000, 1000),
        zoom=zoom,
        transparent=True,
        crop=True,
    )


def _gallery_jobs() -> list:
    """The gallery spec: ``(name, png_pieces, stl_solid, elevation)`` per sample.

    ``png_pieces`` is a list of ``(workplane, rgb)`` (two entries for the two-part
    servo and hinge); ``stl_solid`` is the single (possibly compound) solid exported
    for the interactive viewer.
    """
    from vibe_cading.geometry import Solid
    from vibe_cading.mechanical.gears.helical import HelicalGear
    from vibe_cading.lego.technic_l_liftarm import LegoTechnicLLiftarm
    from vibe_cading.lego_adapters.servos.sg90.servo_mount import (
        ServoMountAssembly,
        ServoMountBase,
        ServoMountClamp,
    )
    from vibe_cading.mechanical.hinge import PrintInPlaceHinge

    # Herringbone (double-helical) gear — two opposite-hand helical halves
    # meeting at the mid-plane chevron.
    gear = HelicalGear(
        module=1.0, teeth=30, face_width=12.0, helix_angle=30,
        bore=6, double_helix=True,
    )
    lift = LegoTechnicLLiftarm()  # default 3x5
    base = ServoMountBase()
    clamp = ServoMountClamp(outer_x=base.outer_size / 2, arm_inner_x=base.arm_inner_x)
    servo_assembly = ServoMountAssembly()  # base + clamp compound, for the STL
    hinge = PrintInPlaceHinge(angle=35)  # shown open; screw_holes=True by default

    return [
        ("gear", [(Solid.from_native(gear.solid), _BLUE)], Solid.from_native(gear.solid), 25.0),
        ("lliftarm", [(Solid.from_native(lift.solid), _RED)], Solid.from_native(lift.solid), 27.0),
        (
            "servo",
            [(Solid.from_native(base.solid), _GREEN), (Solid.from_native(clamp.solid), _ORANGE)],
            Solid.from_native(servo_assembly.solid),
            23.0,
        ),
        (
            "hinge",
            [(Solid.from_native(hinge.leaf_a), _PURPLE), (Solid.from_native(hinge.leaf_b), _AMBER)],
            Solid.from_native(hinge.solid),
            35.0,
        ),
    ]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Regenerate the README sample-gallery assets (assets/sample-*.png + .stl).",
    )
    parser.add_argument(
        "--out-dir", type=Path, default=REPO_ROOT / "assets",
        help="Directory to write sample-<name>.png/.stl into (default: <repo>/assets).",
    )
    parser.add_argument(
        "--stl-tolerance", type=float, default=0.04,
        help="Linear deflection (mm) for STL tessellation (default: 0.04).",
    )
    args = parser.parse_args()

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, png_pieces, stl_solid, elevation in _gallery_jobs():
        png = out_dir / f"sample-{name}.png"
        stl = out_dir / f"sample-{name}.stl"
        _render_png(png_pieces, elevation, png)
        stl_solid.export_stl(stl, tolerance=args.stl_tolerance, angular_tolerance=0.2)
        print(f"wrote {png.name} + {stl.name}")


if __name__ == "__main__":
    main()
