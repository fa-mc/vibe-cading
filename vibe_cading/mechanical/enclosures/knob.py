# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from dataclasses import dataclass
import math

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid


@dataclass
class RibbedKnob:
    """
    Parametric Ribbed Knob / Grip Surface.
    Generates a knob with ribbed/knurled exterior for 3D printing,
    using pure 2D sketches to avoid costly 3D booleans.
    Centered at the origin at Z=0.
    """
    diameter: float = 20.0
    height: float = 12.0
    rib_count: int = 30
    rib_depth: float = 1.0  # How deep the indentations go
    shaft_diameter: float = 6.0
    shaft_depth: float = 8.0
    
    # Optional flat for a D-shaft
    d_shaft_flat_depth: float = 1.0 
    
    @property
    def solid(self) -> Solid:
        """
        Returns the solid knob geometry.
        """
        outer_radius = self.diameter / 2
        inner_radius = outer_radius - self.rib_depth
        
        # Generate a continuous 2D wavy profile for the ribbed perimeter
        pts = []
        # We'll use a high resolution for a smooth 3D printed print
        segments_per_rib = 6
        total_segments = self.rib_count * segments_per_rib
        
        for i in range(total_segments):
            angle = (i / total_segments) * 2 * math.pi
            # create a sine wave offset
            # cos(rib_count * angle) goes from 1 to -1.
            # Scale it to go from 0 to 1, then multiply by rib_depth.
            wave = (math.cos(self.rib_count * angle) + 1) / 2
            r = inner_radius + wave * self.rib_depth
            
            x = r * math.cos(angle)
            y = r * math.sin(angle)
            pts.append((x, y))
            
        bd = require_build123d("RibbedKnob")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XY):
                bd.Polygon(*pts, align=None)
            bd.extrude(amount=self.height)

            # Top and bottom chamfer cutters revolved around Z.
            with bd.BuildSketch(bd.Plane.XZ):
                bd.Polygon(
                    (outer_radius + 5.0, self.height + 5.0),
                    (outer_radius - 1.5, self.height + 5.0),
                    (outer_radius + 5.0, self.height - 1.5),
                    align=None,
                )
            bd.revolve(axis=bd.Axis.Z, revolution_arc=360.0, mode=bd.Mode.SUBTRACT)

            with bd.BuildSketch(bd.Plane.XZ):
                bd.Polygon(
                    (outer_radius + 5.0, -5.0),
                    (outer_radius - 1.5, -5.0),
                    (outer_radius + 5.0, 1.5),
                    align=None,
                )
            bd.revolve(axis=bd.Axis.Z, revolution_arc=360.0, mode=bd.Mode.SUBTRACT)

        shaft_cutter = Solid.from_native(
            bd.Cylinder(radius=self.shaft_diameter / 2.0, height=self.shaft_depth, align=align)
        )
        # Apply the flat for a D-shaft if specified.
        if self.d_shaft_flat_depth > 0:
            flat_offset = (self.shaft_diameter / 2.0) - self.d_shaft_flat_depth
            d_flat_cutter = Solid.from_native(
                bd.Pos(flat_offset, 0.0, -0.1)
                * bd.Box(
                    self.shaft_diameter,
                    self.shaft_diameter,
                    self.shaft_depth + 0.2,
                    align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN),
                )
            )
            shaft_cutter = shaft_cutter.cut(d_flat_cutter)

        return Solid.from_native(bp).cut(shaft_cutter)
