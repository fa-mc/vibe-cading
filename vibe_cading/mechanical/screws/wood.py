# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import math
from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile

# Wood screw sizes (Approximate values for #4, #6, #8, #10, and some imperial fractions)
WOOD_SIZES = {
    "#2":   {"major": 2.2, "clearance": 2.5, "tap": 1.5, "flat_head_dia": 4.3, "flat_head_h": 1.3, "pan_head_dia": 4.2, "pan_head_h": 1.4},
    "#4":   {"major": 2.8, "clearance": 3.2, "tap": 2.0, "flat_head_dia": 5.5, "flat_head_h": 1.7, "pan_head_dia": 5.5, "pan_head_h": 1.7},
    "#6":   {"major": 3.5, "clearance": 4.0, "tap": 2.4, "flat_head_dia": 6.8, "flat_head_h": 2.1, "pan_head_dia": 6.8, "pan_head_h": 2.1},
    "#8":   {"major": 4.2, "clearance": 4.8, "tap": 2.8, "flat_head_dia": 8.1, "flat_head_h": 2.5, "pan_head_dia": 8.1, "pan_head_h": 2.5},
    "#10":  {"major": 4.8, "clearance": 5.5, "tap": 3.2, "flat_head_dia": 9.2, "flat_head_h": 2.8, "pan_head_dia": 9.2, "pan_head_h": 2.8},
    "3/16": {"major": 4.76, "clearance": 5.5, "tap": 3.2, "flat_head_dia": 9.0, "flat_head_h": 2.8, "pan_head_dia": 9.0, "pan_head_h": 2.8},
}

class WoodScrew:
    """Standard wood and self-tapping screws."""
    def __init__(self, size: Literal["#2", "#4", "#6", "#8", "#10", "3/16"], length: float, head_type: Literal["flat", "pan"] = "flat", drive_type: Literal["phillips", "hex", "slotted", "torx"] = "phillips"):
        if size not in WOOD_SIZES:
            raise ValueError(f"Unsupported wood screw size: {size}. Available: {list(WOOD_SIZES.keys())}")
            
        data = WOOD_SIZES[size]
        self.head_type = head_type.lower()
        
        if self.head_type == "flat":
            self.head_diameter = data["flat_head_dia"]
            self.head_height = data["flat_head_h"]
        elif self.head_type in ["pan", "button", "round"]:
            self.head_type = "pan"
            self.head_diameter = data["pan_head_dia"]
            self.head_height = data["pan_head_h"]
        else:
            raise ValueError(f"WoodScrew usually does not support {head_type}")
            
        self.major_diameter = data["major"]
        self.length = length
        self.clearance_diameter = data["clearance"]
        self.tap_diameter = data["tap"]
        self.head_angle = 82.0 # Standard imperial wood screws are 82 degrees
        self.drive_type = drive_type

    @property
    def solid(self) -> Solid:
        """Generates the positive physical model of the wood screw (with a tapered tip)."""
        bd = require_build123d("WoodScrew")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        r = self.major_diameter / 2.0

        # Wood screws typically have a pointed tip.
        # We will devote the last roughly ~2mm (or 20% of length, whichever is smaller) to a point
        tip_length = min(2.0, self.length * 0.2)
        straight_length = self.length - tip_length

        # Base straight shaft
        shaft_straight = Solid.from_native(
            bd.Pos(0.0, 0.0, -straight_length)
            * bd.Cylinder(radius=r, height=straight_length, align=align)
        )
        # Tapered tip (0.1 mm radius tip = practically a point)
        tip = Solid.from_native(
            bd.Pos(0.0, 0.0, -straight_length - tip_length)
            * bd.Cone(bottom_radius=0.1, top_radius=r, height=tip_length, align=align)
        )
        shaft = shaft_straight.union(tip)

        # Build head
        if self.head_type == "flat":
            r1 = self.head_diameter / 2.0
            angle_rad = math.radians(self.head_angle / 2.0)
            physical_cone_height = (r1 - r) / math.tan(angle_rad)
            head = Solid.from_native(
                bd.Pos(0.0, 0.0, -physical_cone_height)
                * bd.Cone(
                    bottom_radius=r,
                    top_radius=r1,
                    height=physical_cone_height,
                    align=align,
                )
            )
            return shaft.union(head)

        head_shape = bd.Cylinder(
            radius=self.head_diameter / 2.0,
            height=self.head_height,
            align=align,
        )
        try:
            top_edges = head_shape.edges().filter_by_position(
                bd.Axis.Z, self.head_height - 1e-6, self.head_height + 1e-6
            )
            head_shape = head_shape.fillet(self.head_height * 0.4, top_edges)
        except Exception:
            pass
        return shaft.union(Solid.from_native(head_shape))

    def to_cutter(self, profile: ProfileSpec = None, fit: str = "clearance") -> Solid:
        """Boolean-subtraction tool for the wood screw.

        :param profile: Optional :class:`ToleranceProfile`, profile name
            string, or ``None`` (resolved via :func:`resolve_profile`).
            Forwarded to the underlying :class:`CounterboreHole`.
        :param fit: ``"clearance"`` (free-pass), ``"tap"`` (pilot bore
            for the threaded tip), or ``"interference"`` (press fit).
        """
        if fit == "clearance":
            shaft_dia = self.clearance_diameter
        elif fit == "tap":
            shaft_dia = self.tap_diameter
        elif fit == "interference":
            shaft_dia = self.major_diameter - 0.2
        else:
            raise ValueError(
                f"WoodScrew to_cutter fit must be 'clearance', 'tap', or "
                f"'interference', got {fit!r}"
            )

        from vibe_cading.mechanical.holes import CounterboreHole
        prof = resolve_profile(profile)

        hole = CounterboreHole(
            shaft_diameter=shaft_dia,
            shaft_depth=self.length,
            head_diameter=self.head_diameter,
            head_depth=self.head_height,
            head_type="cylinder" if self.head_type != "flat" else "cone",
            head_angle=self.head_angle if self.head_type == "flat" else 90.0,
            profile=prof,
        )
        return Solid.from_native(hole.to_cutter())

