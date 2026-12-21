# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d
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
        bd = require_build123d("AxleToPinBoreAdapter")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        # D1: Base Cross Axle (1 stud = 8.0 mm)
        # We disable lead_in to avoid a notch at Z=8.0 (the union seam).
        # We also disable corner_radius to prevent boolean sweeping errors when shrunk.
        # We pass `self.axle_shrink` to clearance to shrink the axle geometry.
        axle_obj = TechnicAxle(studs=1, clearance=self.axle_shrink, lead_in=0.0, corner_radius=0.0)
        axle_base = bd.Solid(axle_obj.solid.to_ocp())

        # Apply standard Lego lead-in chamfer only to the bottom insertion face (<Z)
        lead_in = TechnicAxle.DEFAULT_LEAD_IN
        z_bot = axle_base.bounding_box().min.Z
        bot_edges = [
            e for e in axle_base.edges()
            if abs(e.bounding_box().min.Z - z_bot) < 1e-5
            and abs(e.bounding_box().max.Z - z_bot) < 1e-5
        ]
        axle_part = axle_base.chamfer(lead_in, None, bot_edges)

        # D2: Round Pin-Rod Extension
        # Extends from Z=8.0 to Z=15.0
        # Standard pin axle socket diameter is 3.2 mm. We apply a 0.1 mm reduction
        # clearance for a smooth insertion fit, resulting in a target rod OD.
        rod_cyl = bd.Pos(0.0, 0.0, 8.0) * bd.Cylinder(
            radius=self.rod_diameter / 2.0, height=7.0, align=align_min
        )
        z_top = rod_cyl.bounding_box().max.Z
        top_edges = [
            e for e in rod_cyl.edges()
            if abs(e.bounding_box().min.Z - z_top) < 1e-5
            and abs(e.bounding_box().max.Z - z_top) < 1e-5
        ]
        # 0.5 mm chamfer for guiding the pin on
        rod_part = rod_cyl.chamfer(0.5, None, top_edges)

        axle_solid = Solid.from_native(axle_part)
        rod_solid = Solid.from_native(rod_part)

        # Combine both sections and rotate the final assembly by 45 degrees around Z.
        # This optimizes the printing paths for horizontal FDM print orientation.
        combined = axle_solid.union(rod_solid).rotate("Z", 45.0)

        # Validation: check for contiguous single solid
        assert combined.solid_count == 1, "Expected single solid."
        self.axle: Solid = axle_solid
        self.rod: Solid = rod_solid
        self._solid = combined

    @property
    def solid(self) -> Solid:
        return self._solid
