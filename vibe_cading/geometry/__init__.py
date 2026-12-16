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

"""Backend-neutral 3D geometry boundary package for vibe-cading."""

from __future__ import annotations

from vibe_cading.geometry.bbox import BBox
from vibe_cading.geometry.io import export_step, export_stl, import_step
from vibe_cading.geometry.solid import GeometryError, Solid
from vibe_cading.geometry.svg import DEFAULT_VIEWS, NAMED_VIEWS, export_svg, render_svg

__all__ = [
    "BBox",
    "DEFAULT_VIEWS",
    "GeometryError",
    "NAMED_VIEWS",
    "Solid",
    "export_step",
    "export_stl",
    "export_svg",
    "import_step",
    "render_svg",
]
