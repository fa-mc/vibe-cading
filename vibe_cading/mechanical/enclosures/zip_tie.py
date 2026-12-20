# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from dataclasses import dataclass

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid


@dataclass
class ZipTieAnchor:
    """
    Parametric Zip-tie Anchor.
    A simple bridge structure meant to be unioned onto a surface.
    Centered at the Z=0 plane. Length goes along X, width along Y.
    """
    width: float = 8.0     # The length along the zip tie path (Y)
    length: float = 12.0   # The perpendicular length (X)
    height: float = 6.0    # Total height of the anchor
    slot_width: float = 5.0 # Width of the zip tie (Y)
    slot_height: float = 2.0 # Thickness of the zip tie (Z)
    bridge_thickness: float = 2.0 # Material above the slot (Z)
    
    @property
    def solid(self) -> Solid:
        """
        Returns the additive geometry for the zip-tie anchor.
        """
        # Create a 2D profile on the XZ plane and extrude along Y (width)
        # We start at the bottom-left, go up to slot_height, right by (length-slot_width)/2, etc.
        # Actually easier to extrude the solid shape and apply a cut, or sketch a wire.
        
        # Let's sketch it directly.
        # The bridge profile has two legs and a top bridge. 
        # But wait, it's an anchor so the slot goes completely through the width.
        # This means the profile on XZ plane is an inverted 'U' if the slot is flush with the ground.
        # Let's create an outer rectangle and subtract an inner rectangle, then extrude.
        
        # Simpler 2D pure sketch:
        w = self.length / 2
        sw = self.slot_width / 2
        h = self.height
        sh = self.slot_height
        
        pts = [
            (w, 0),        # Bottom right
            (w, h),        # Top right
            (-w, h),       # Top left
            (-w, 0),       # Bottom left
            (-sw, 0),      # Inner bottom left
            (-sw, sh),     # Inner top left
            (sw, sh),      # Inner top right
            (sw, 0),       # Inner bottom right
        ]
        
        bd = require_build123d("ZipTieAnchor")
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XZ):
                bd.Polygon(*pts, align=None)
            bd.extrude(amount=self.width / 2.0, both=True)
            try:
                top_edges = [
                    e
                    for e in bp.part.edges()
                    if abs(e.bounding_box().min.Z - h) < 1e-4
                    and abs(e.bounding_box().max.Z - h) < 1e-4
                ]
                if top_edges:
                    bd.fillet(top_edges, radius=self.bridge_thickness * 0.45)
            except Exception:
                pass  # Failsafe

        return Solid.from_native(bp)
