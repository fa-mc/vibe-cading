# SPDX-License-Identifier: Apache-2.0

"""Shared lazy-import helper for native ``build123d`` model modules.

Deliberately defines zero classes so ``engine_api.json`` stays unaffected and
imports zero CAD kernels at module load time.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import sys
from collections.abc import Sequence
from typing import Any


def _cadquery_ocp_present() -> bool:
    """Return True if ``cadquery`` or ``cadquery-ocp`` appears installed/loaded."""
    if "cadquery" in sys.modules:
        return True
    try:
        if importlib.util.find_spec("cadquery") is not None:
            return True
    except (ImportError, ValueError):
        pass
    try:
        importlib.metadata.distribution("cadquery-ocp")
        return True
    except importlib.metadata.PackageNotFoundError:
        return False


def require_build123d(owner: str = "This component") -> Any:
    """Lazily import and return the ``build123d`` module.

    Raises an actionable ``ImportError`` naming *owner* when the optional
    ``build123d`` backend is not installed. When ``cadquery`` /
    ``cadquery-ocp`` is present, recommends the non-clobbering dual-backend
    ``--no-deps`` command so ``cadquery-ocp-novtk`` does not overwrite ``OCP``.
    """
    try:
        import build123d as bd
    except ImportError as exc:
        if _cadquery_ocp_present():
            raise ImportError(
                f"{owner} requires the 'build123d' backend. CadQuery / cadquery-ocp "
                "is installed — install build123d without replacing OCP via: "
                "pip install --no-deps build123d==0.12.0 && "
                "pip install -r requirements-ci-build123d-deps.txt (see README.md)."
            ) from exc
        raise ImportError(
            f"{owner} requires the 'build123d' backend. "
            "Install it with: pip install 'build123d>=0.12,<1.0'"
        ) from exc
    return bd


def axle_cross_section_b123d(
    tip_to_tip: float,
    arm_width: float,
    length: float,
) -> Any:
    """Return a native ``build123d.Solid`` Lego Technic ``+`` cross-section.

    Intersection of a bounding cylinder (radius ``tip_to_tip / 2``) with two
    perpendicular rectangular prisms (``tip_to_tip × arm_width`` and
    ``arm_width × tip_to_tip``), centred in XY and spanning ``Z ∈ [0, length]``.
    """
    from vibe_cading.geometry import Solid

    bd = require_build123d("axle_cross_section_b123d")
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    cyl = Solid.from_native(
        bd.Cylinder(radius=tip_to_tip / 2.0, height=length, align=align_min)
    )
    arm_h = Solid.from_native(
        bd.Box(tip_to_tip, arm_width, length, align=align_min)
    )
    arm_v = Solid.from_native(
        bd.Box(arm_width, tip_to_tip, length, align=align_min)
    )
    return bd.Solid(cyl.intersect(arm_h.union(arm_v)).to_ocp())


def rounded_box_b123d(
    width: float,
    depth: float,
    height: float,
    corner_r: float,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> Any:
    """Return a backend-neutral ``vibe_cading.geometry.Solid`` axis-aligned box
    with vertical corner fillets.

    Footprint is centred on ``(center[0], center[1])`` and spans
    ``Z ∈ [center[2], center[2] + height]``.
    """
    from vibe_cading.geometry import Solid

    bd = require_build123d("rounded_box_b123d")
    cx, cy, cz = center
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    box = bd.Pos(cx, cy, cz) * bd.Box(width, depth, height, align=align_min)
    if corner_r > 0:
        box = box.fillet(corner_r, box.edges().filter_by(bd.Axis.Z))
    return Solid.from_native(box)


def engraved_labels_b123d(
    specs: Sequence[tuple[str, tuple[float, float, float]]],
    *,
    fontsize: float,
    depth: float,
    labels: bool = True,
    kind: str = "regular",
) -> Any:
    """Build one ``Solid`` compound of extruded ``build123d.Text`` glyphs.

    Returns ``None`` when *labels* is ``False`` or *specs* is empty.  Each
    glyph is centred in XY on ``(x, y)`` and spans ``[z - depth / 2, z + depth / 2]``
    along Z (intentionally fixing ``cq_utils.engraved_labels``, where
    ``cq.Workplane.text(..., distance=depth)`` extruded ``[0, +depth]`` rather
    than symmetrically — cutting only ``depth / 2`` into the top face).
    """
    if not labels or not specs:
        return None

    from vibe_cading.geometry import Solid

    bd = require_build123d("engraved_labels_b123d")
    style_map = {
        "regular": bd.FontStyle.REGULAR,
        "bold": bd.FontStyle.BOLD,
        "italic": bd.FontStyle.ITALIC,
    }
    font_style = style_map.get(kind, bd.FontStyle.REGULAR)
    glyphs = []
    for text, (x, y, z) in specs:
        t_sk = bd.Text(
            text,
            font_size=fontsize,
            font_style=font_style,
            align=(bd.Align.CENTER, bd.Align.CENTER),
        )
        glyphs.append(bd.Pos(x, y, z - depth / 2.0) * bd.extrude(t_sk, amount=depth))
    return Solid.from_native(bd.Compound(children=glyphs))
