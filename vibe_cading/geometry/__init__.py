# SPDX-License-Identifier: Apache-2.0

"""Backend-neutral 3D geometry boundary package for vibe-cading."""

from __future__ import annotations

from vibe_cading.geometry.bbox import BBox
from vibe_cading.geometry.io import export_3mf, export_step, export_stl, import_step
from vibe_cading.geometry.solid import GeometryError, Solid
from vibe_cading.geometry.svg import DEFAULT_VIEWS, NAMED_VIEWS, export_svg, render_svg

__all__ = [
    "BBox",
    "DEFAULT_VIEWS",
    "GeometryError",
    "NAMED_VIEWS",
    "Solid",
    "export_3mf",
    "export_step",
    "export_stl",
    "export_svg",
    "import_step",
    "render_svg",
]
