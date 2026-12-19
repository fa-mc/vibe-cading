# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import cadquery as cq

from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile


@dataclass
class PcbStandoffs:
    """
    Parametric PCB Standoffs.
    Generates an array of cylindrical mounting pillars with pilot holes.
    The primary interface (bottom of the pillars) sits at Z=0.
    """
    positions: List[Tuple[float, float]]
    height: float = 6.0
    outer_diameter: float = 5.0
    hole_diameter: float = 2.4  # Pilot hole for M3 self-tapping screw
    hole_depth: float = 5.0
    profile: ProfileSpec = None

    @property
    def solid(self) -> Solid:
        """
        Returns the additive geometry for the standoffs.
        """
        if not self.positions:
            return Solid.empty()

        # Create the base pillars
        result = cq.Workplane("XY").pushPoints(self.positions).circle(self.outer_diameter / 2).extrude(self.height)

        from vibe_cading.mechanical.holes import ClearanceHole
        prof = resolve_profile(self.profile)

        # hole_diameter is already the intended size including clearances for pilot.
        # But we create a ClearanceHole going down into the standoff.
        # It's at Z=self.height.
        hole_def = ClearanceHole(self.hole_diameter, self.hole_depth, prof)
        # Note: the ClearanceHole points into -Z.
        # Translate to height and apply at all positions
        # ClearanceHole bakes its own through-hole overcut (100 mm) per class.
        hole_cutter = hole_def.to_cutter().translate((0, 0, self.height)).to_cadquery()

        for pos in self.positions:
            result = result.cut(hole_cutter.translate((pos[0], pos[1], 0)))
        return Solid.from_native(result)
