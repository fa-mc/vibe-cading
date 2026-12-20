# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

from vibe_cading._b123d_utils import require_build123d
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

        # Create the base pillars natively in build123d.
        bd = require_build123d("PcbStandoffs")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        with bd.BuildPart() as bp:
            with bd.Locations([(x, y, 0.0) for x, y in self.positions]):
                bd.Cylinder(radius=self.outer_diameter / 2.0, height=self.height, align=align)
        result = Solid.from_native(bp)

        from vibe_cading.mechanical.holes import ClearanceHole
        prof = resolve_profile(self.profile)

        # ClearanceHole points into -Z and bakes its own through-hole overcut.
        hole_def = ClearanceHole(self.hole_diameter, self.hole_depth, prof)
        hole_cutter = hole_def.to_cutter().translate((0.0, 0.0, self.height))

        for pos in self.positions:
            result = result.cut(hole_cutter.translate((pos[0], pos[1], 0.0)))
        return result
