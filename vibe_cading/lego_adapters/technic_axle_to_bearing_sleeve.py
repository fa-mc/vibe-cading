# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d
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
        bd = require_build123d("TechnicAxleToBearingSleeve")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        # 1. Retaining flange disc at the base
        flange = Solid.from_native(
            bd.Cylinder(
                radius=self.flange_od / 2.0,
                height=self.flange_thickness,
                align=align_min,
            )
        )

        # 2. Cylindrical sleeve body on top of the flange
        sleeve = Solid.from_native(
            bd.Pos(0.0, 0.0, self.flange_thickness)
            * bd.Cylinder(
                radius=self.bearing_id / 2.0,
                height=self.length,
                align=align_min,
            )
        )
        part = flange.union(sleeve)

        # 3. Cut the cross-axle bore using TechnicAxleHole
        total_height = self.flange_thickness + self.length
        bore = TechnicAxleHole(depth=total_height)
        return part.cut(bore.solid)

    @property
    def solid(self) -> Solid:
        return self._solid
