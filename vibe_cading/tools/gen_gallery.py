# SPDX-License-Identifier: Apache-2.0

"""Regenerate the README sample-gallery assets under ``assets/``.

For each gallery model this renders a shaded PNG thumbnail (VTK offscreen, at
per-model oblique three-quarter camera angles) and exports an interactive STL
(via :meth:`Solid.export_stl`) that GitHub's native 3D viewer can rotate. The
README wraps each ``sample-<name>.png`` thumbnail in a link to ``sample-<name>.stl``.

**These assets are decorative and regenerate-on-demand.** VTK/OCCT tessellation is
host-dependent, so they are NOT byte-reproducible across machines.

The renderer uses VTK (installed via the optional dual-backend / VTK environment),
so this tool adds no runtime dependency to the default ``build123d`` install. The
optional content-crop uses Pillow if importable and is skipped otherwise. Oblique
three-quarter views are chosen per model so rotationally-symmetric parts and
exploded multi-part assemblies read cleanly at thumbnail size.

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

# Per-piece RGB (0..1) palette for showcase renders.
_BLUE = (0.24, 0.50, 0.94)
_CRIMSON = (0.85, 0.22, 0.20)
_SLATE = (0.38, 0.44, 0.52)
_CHARCOAL = (0.22, 0.25, 0.29)
_TEAL = (0.16, 0.64, 0.58)
_ORANGE = (0.94, 0.53, 0.14)
_PURPLE = (0.54, 0.43, 0.86)
_AMBER = (0.95, 0.64, 0.18)


def _render_png(
    pieces: list,
    azimuth: float,
    elevation: float,
    out_png: Path,
    zoom: float = 1.04,
) -> None:
    """Delegate transparent thumbnail rendering to ``tools.render_png``."""
    _vtk_render_png(
        pieces,
        out_png,
        azimuth=azimuth,
        elevation=elevation,
        size=(1000, 1000),
        zoom=zoom,
        transparent=True,
        crop=True,
    )


def _gallery_jobs() -> list:
    """The gallery spec: ``(name, png_pieces, stl_solid, azimuth, elevation)`` per sample.

    ``png_pieces`` is a list of ``(solid, rgb)``; ``stl_solid`` is the single
    (possibly compound) solid exported for GitHub's interactive 3D STL viewer.
    """
    from vibe_cading.geometry import Solid
    from vibe_cading.lego.belts.drive import TechnicBeltDrive
    from vibe_cading.mechanical.gears.helical import HelicalGear
    from vibe_cading.mechanical.hinge import PrintInPlaceHinge
    from vibe_cading.rc.wheels.modular_assembly import ModularRcWheel

    # 1. Herringbone (double-helical) gear — precision involute B-Rep geometry.
    gear = HelicalGear(
        module=1.0, teeth=30, face_width=12.0, helix_angle=30,
        bore=6, double_helix=True,
    )

    # 2. Solved two-pulley Lego Technic timing belt drive (16T:24T on 6-stud grid).
    drive = TechnicBeltDrive.create(
        teeth_a=16,
        teeth_b=24,
        stud_distance=6.0,
        bore_a="axle",
        bore_b="axle",
        one_piece=True,
    )
    pulley_a = drive.positioned_pulley_a()
    pulley_b = drive.positioned_pulley_b()
    belt = drive.installed_belt_solid
    belt_drive_stl = Solid.compound([pulley_a, pulley_b, belt])

    # 3. 3-piece modular scale RC wheel (5-bolt hub + spoked core + mesh faceplate),
    # exploded along the axle axis so all three interlocking parts read cleanly.
    wheel = ModularRcWheel(
        preset="2.2_mt",
        hub_interface="basher_5bolt",
        faceplate="mesh",
        exploded=0.0,
    )
    wheel_hub = wheel.hub.solid.translate((0.0, 0.0, -56.0))
    wheel_core = wheel.core.solid
    wheel_face = wheel.faceplate.solid.translate(
        (0.0, 0.0, wheel.core.spec.web_thickness + 26.0)
    )
    wheel_stl = Solid.compound([wheel_hub, wheel_core, wheel_face])

    # 4. Print-in-place hinge with calibrated clearances & countersunk M3 cutters.
    hinge = PrintInPlaceHinge(angle=35)

    return [
        ("gear", [(gear.solid, _BLUE)], gear.solid, -30.0, 25.0),
        (
            "beltdrive",
            [(pulley_a, _TEAL), (pulley_b, _ORANGE), (belt, _CHARCOAL)],
            belt_drive_stl,
            -32.0,
            38.0,
        ),
        (
            "wheel",
            [(wheel_hub, _ORANGE), (wheel_core, _SLATE), (wheel_face, _CRIMSON)],
            wheel_stl,
            -54.0,
            18.0,
        ),
        (
            "hinge",
            [(hinge.leaf_a, _PURPLE), (hinge.leaf_b, _AMBER)],
            hinge.solid,
            -30.0,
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
    for name, png_pieces, stl_solid, azimuth, elevation in _gallery_jobs():
        png = out_dir / f"sample-{name}.png"
        stl = out_dir / f"sample-{name}.stl"
        _render_png(png_pieces, azimuth, elevation, png)
        stl_solid.export_stl(stl, tolerance=args.stl_tolerance, angular_tolerance=0.2)
        print(f"wrote {png.name} + {stl.name}")


if __name__ == "__main__":
    main()
