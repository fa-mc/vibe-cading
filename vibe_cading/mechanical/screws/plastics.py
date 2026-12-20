# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import math
from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece

PLASTIC_SCREW_SIZES = {
    "M2": {"major_dia": 2.0, "core_dia": 1.2, "pilot_dia": 1.6, "pan_head_dia": 4.0, "pan_head_h": 1.6, "flat_head_dia": 3.8, "flat_head_h": 1.2},
    "M2.5": {"major_dia": 2.5, "core_dia": 1.5, "pilot_dia": 2.0, "pan_head_dia": 5.0, "pan_head_h": 2.1, "flat_head_dia": 4.7, "flat_head_h": 1.5},
    "M3": {"major_dia": 3.0, "core_dia": 1.8, "pilot_dia": 2.4, "pan_head_dia": 6.0, "pan_head_h": 2.4, "flat_head_dia": 5.5, "flat_head_h": 1.65},
    "M4": {"major_dia": 4.0, "core_dia": 2.3, "pilot_dia": 3.2, "pan_head_dia": 8.0, "pan_head_h": 3.1, "flat_head_dia": 8.4, "flat_head_h": 2.7},
    "M5": {"major_dia": 5.0, "core_dia": 2.8, "pilot_dia": 4.0, "pan_head_dia": 10.0, "pan_head_h": 3.8, "flat_head_dia": 9.3, "flat_head_h": 2.7},
}

class PlasticsScrew:
    """
    Self-tapping / thread-forming screws designed for plastics (e.g. PT screws).
    """
    def __init__(
        self,
        length: float,
        major_diameter: float,
        core_diameter: float,
        pilot_diameter: float,
        head_diameter: float,
        head_height: float,
        head_type: Literal["pan", "flat"] = "pan",
        drive_type: Literal["phillips", "hex", "slotted", "torx"] = "phillips",
        head_angle: float = 90.0,
    ):
        self.length = float(length)
        self.major_diameter = float(major_diameter)
        self.core_diameter = float(core_diameter)
        self.pilot_diameter = float(pilot_diameter)
        self.head_diameter = float(head_diameter)
        self.head_height = float(head_height)
        self.head_type = head_type.lower()
        self.drive_type = drive_type
        self.head_angle = float(head_angle)

    @classmethod
    def from_size(cls, size: Literal["M2", "M2.5", "M3", "M4", "M5"], length: float, head_type: Literal["pan", "flat"] = "pan", drive_type: Literal["phillips", "hex", "slotted", "torx"] = "phillips") -> "PlasticsScrew":
        size = size.upper()
        if size not in PLASTIC_SCREW_SIZES:
            raise ValueError(f"Unsupported plastic screw size: {size}. Available: {list(PLASTIC_SCREW_SIZES.keys())}")
        
        data = PLASTIC_SCREW_SIZES[size]
        head_type = head_type.lower()

        if head_type == "flat":
            head_dia = data["flat_head_dia"]
            head_h = data["flat_head_h"]
            head_angle = 90.0
        elif head_type == "pan":
            head_dia = data["pan_head_dia"]
            head_h = data["pan_head_h"]
            head_angle = 0.0
        else:
            raise ValueError(f"Unsupported head type: {head_type}. Choose 'flat' or 'pan'.")

        return cls(
            length=length,
            major_diameter=data["major_dia"],
            core_diameter=data["core_dia"],
            pilot_diameter=data["pilot_dia"],
            head_diameter=head_dia,
            head_height=head_h,
            head_type=head_type,
            drive_type=drive_type,
            head_angle=head_angle
        )

    @property
    def solid(self) -> Solid:
        bd = require_build123d("PlasticsScrew")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        shaft_shape = bd.Pos(0.0, 0.0, -self.length) * bd.Cylinder(
            radius=self.major_diameter / 2.0,
            height=self.length,
            align=align,
        )
        bottom_edges = shaft_shape.edges().filter_by_position(
            bd.Axis.Z, -self.length - 1e-6, -self.length + 1e-6
        )
        shaft = Solid.from_native(shaft_shape.fillet(0.2, bottom_edges))
        core = Solid.from_native(
            bd.Pos(0.0, 0.0, -self.length)
            * bd.Cylinder(
                radius=self.core_diameter / 2.0,
                height=self.length,
                align=align,
            )
        )

        if self.head_type == "flat":
            r1 = self.head_diameter / 2.0
            r2 = self.major_diameter / 2.0
            angle_rad = math.radians(self.head_angle / 2.0)
            physical_cone_height = (r1 - r2) / math.tan(angle_rad)
            head = Solid.from_native(
                bd.Pos(0.0, 0.0, -physical_cone_height)
                * bd.Cone(
                    bottom_radius=r2,
                    top_radius=r1,
                    height=physical_cone_height,
                    align=align,
                )
            )
        else:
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
            head = Solid.from_native(head_shape)

        return core.union(shaft).union(head)

    def to_cutter(self, profile: ProfileSpec = None, fit: str = "tap") -> Solid:
        """Boolean-subtraction tool for self-tapping plastics screws.

        :param profile: Optional :class:`ToleranceProfile`, profile name
            string, or ``None`` (resolved via :func:`resolve_profile`).
            Forwarded to the underlying :class:`CounterboreHole`.
        :param fit: ``"tap"`` (pilot-bore for thread-forming) or
            ``"clearance"`` (free-pass for the major shank).  Defaults to
            ``"tap"`` since the dominant use-case for plastics screws is
            thread-forming into a pilot hole.
        """
        if fit == "tap":
            shaft_dia = self.pilot_diameter
        elif fit == "clearance":
            # Add the historical ``+0.1`` per-side fudge on top of the
            # major diameter so plastics-clearance bores end up slightly
            # looser than tap; the profile then adds ``free.radial`` on
            # top inside ``CounterboreHole``.
            shaft_dia = self.major_diameter + 0.2
        else:
            raise ValueError(
                f"PlasticsScrew to_cutter fit must be 'tap' or 'clearance', got {fit!r}"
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

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show M3-10 pan/flat plastics screws each with their tap cutter."""
        screw1 = cls.from_size("M3", 10, head_type="pan")
        screw2 = cls.from_size("M3", 10, head_type="flat")

        return [
            (screw1.solid.translate((-5, 0, 0)),                  "M3 Pan",      "royalblue"),
            (screw1.to_cutter(fit="tap").translate((-5, 10, 0)),  "Pan Cutter",  "gold"),
            (screw2.solid.translate(( 5, 0, 0)),                  "M3 Flat",     "tomato"),
            (screw2.to_cutter(fit="tap").translate(( 5, 10, 0)),  "Flat Cutter", "seagreen"),
        ]
