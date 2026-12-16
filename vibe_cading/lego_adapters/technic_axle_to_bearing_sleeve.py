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


from __future__ import annotations

import cadquery as cq

from vibe_cading.geometry import Solid
from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole


class TechnicAxleToBearingSleeve:
    """Adapter sleeve coupling a Lego Technic axle to any ball bearing with ID >= 5 mm.

    The sleeve slips onto the cross-shaped Technic axle and sits inside the
    bearing inner race, bridging the axle's nominal 5 mm tip-to-tip envelope
    to the bearing's actual inner diameter.  A single thin flange on one end
    prevents the sleeve from passing through the bearing.

    The bore profile is sourced from :class:`TechnicAxleHole`, which uses the
    Technic axle hole dimensions for a correct sliding fit on the cross-shaped
    shaft.  The outer diameter is sized to match the target bearing's inner
    diameter, making this a generic Lego↔non-Lego bridge for any bearing
    bearing ID >= 5 mm (e.g. MR105, MR126, 608, etc.).

    Origin
    ------
    Z = 0 is the flat face of the retaining flange (the print bed).  The
    sleeve body extends upward into +Z.

    Parameters
    ----------
    bearing_id:
        Inner diameter of the target ball bearing (mm).  Must be >= 5 mm
        (the nominal Technic axle envelope).  The sleeve OD matches this
        value for a press / snug fit in the inner race.
    length:
        Axial length of the cylindrical sleeve body (mm).
    flange_od:
        Outer diameter of the retaining flange (mm).  Must be larger than
        ``bearing_id`` to prevent the sleeve from passing through.
    flange_thickness:
        Axial thickness of the retaining flange (mm).
    """

    def __init__(
        self,
        bearing_id: float = 5.0,
        length: float = 2.5,
        flange_od: float = 7.0,
        flange_thickness: float = 0.8,
    ):
        self.bearing_id = bearing_id
        self.length = length
        self.flange_od = flange_od
        self.flange_thickness = flange_thickness

        self._solid: Solid = self._build()

    def _build(self) -> Solid:
        """Construct the sleeve solid."""
        # 1. Retaining flange disc at the base
        part = (
            cq.Workplane("XY")
            .circle(self.flange_od / 2)
            .extrude(self.flange_thickness)
        )

        # 2. Cylindrical sleeve body on top of the flange
        part = (
            part
            .faces(">Z")
            .workplane()
            .circle(self.bearing_id / 2)
            .extrude(self.length)
        )

        # 3. Cut the cross-axle bore using TechnicAxleHole
        total_height = self.flange_thickness + self.length
        bore = TechnicAxleHole(depth=total_height)
        part = part.cut(bore.solid.to_cadquery())

        return Solid.from_native(part)

    @property
    def solid(self) -> Solid:
        return self._solid
