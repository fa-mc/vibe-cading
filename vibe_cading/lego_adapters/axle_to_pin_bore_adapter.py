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
from vibe_cading.lego.technic_axle import TechnicAxle

class AxleToPinBoreAdapter:
    """Special 2-stud adapter: bottom half is a cross axle, top half is a round rod
    designed to fit into the hollow inner bore of a standard Technic pin."""

    def __init__(self, axle_shrink: float = 0.02, rod_diameter: float = 3.40):
        self.axle_shrink = axle_shrink
        self.rod_diameter = rod_diameter
        self._solid: Solid | None = None
        self._build()

    def _build(self) -> None:
        # D1: Base Cross Axle (1 stud = 8.0 mm)
        # We disable lead_in to avoid a notch at Z=8.0 (the union seam).
        # We also disable corner_radius to prevent boolean sweeping errors when shrunk.
        # We pass `self.axle_shrink` to clearance to shrink the axle geometry.
        axle_obj = TechnicAxle(studs=1, clearance=self.axle_shrink, lead_in=0.0, corner_radius=0.0)
        axle_base = axle_obj.solid.to_cadquery()

        # Apply standard Lego lead-in chamfer only to the bottom insertion face (<Z)
        lead_in = TechnicAxle.DEFAULT_LEAD_IN
        axle_wp = axle_base.faces("<Z").edges().chamfer(lead_in)

        # D2: Round Pin-Rod Extension
        # Extends from Z=8.0 to Z=15.0
        # Standard pin axle socket diameter is 3.2 mm. We apply a 0.1 mm reduction
        # clearance for a smooth insertion fit, resulting in a target rod OD.
        rod_wp = (
            cq.Workplane("XY")
            .workplane(offset=8.0)
            .circle(self.rod_diameter / 2)
            .extrude(7.0)
            .faces(">Z")
            .edges()
            .chamfer(0.5)  # 0.5 mm chamfer for guiding the pin on
        )

        # Combine both sections and rotate the final assembly by 45 degrees around Z.
        # This optimizes the printing paths for horizontal FDM print orientation.
        combined = axle_wp.union(rod_wp).rotate((0, 0, 0), (0, 0, 1), 45)

        # Validation: check for contiguous single solid
        assert len(combined.solids().vals()) == 1, "Expected single solid."
        self.axle: Solid = Solid.from_native(axle_wp)
        self.rod: Solid = Solid.from_native(rod_wp)
        self._solid = Solid.from_native(combined)

    @property
    def solid(self) -> Solid:
        return self._solid
