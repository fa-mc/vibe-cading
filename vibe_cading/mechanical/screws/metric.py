# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import math
from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.screws.constants import METRIC_SIZES
from vibe_cading.mechanical.screws.drives import (
    FastenerDrive,
    HexDrive,
    PhillipsDrive,
    SlottedDrive,
    TorxDrive,
)
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece

class MetricMachineScrew:
    """Standard ISO metric machine screws."""
    def __init__(
        self,
        length: float,
        major_diameter: float,
        head_diameter: float,
        head_height: float,
        clearance_diameter: float,
        tap_diameter: float,
        head_type: Literal["socket", "flat", "pan"] = "socket",
        drive_type: Literal["hex", "phillips", "slotted", "torx"] = "hex",
        head_angle: float = 90.0,
        drive: FastenerDrive = None
    ):
        self.length = float(length)
        self.major_diameter = float(major_diameter)
        self.head_diameter = float(head_diameter)
        self.head_height = float(head_height)
        self.clearance_diameter = float(clearance_diameter)
        self.tap_diameter = float(tap_diameter)
        self.head_type = head_type.lower()
        self.drive_type = drive_type
        self.head_angle = float(head_angle)
        self.drive = drive

    @classmethod
    def from_size(cls, size: Literal["M2", "M2.5", "M3", "M4", "M5"], length: float, head_type: Literal["socket", "flat", "pan"] = "socket", drive_type: Literal["hex", "phillips", "slotted", "torx"] = "hex") -> "MetricMachineScrew":
        """Factory method to create a MetricMachineScrew from a standardized string identifier (e.g., 'M3')."""
        size = size.upper()
        if size not in METRIC_SIZES:
            raise ValueError(f"Unsupported metric size: {size}. Available: {list(METRIC_SIZES.keys())}")

        data = METRIC_SIZES[size]
        head_type = head_type.lower()

        if head_type == "flat":
            head_dia = data["flat_head_dia"]
            head_h = data["flat_head_h"]
        elif head_type == "socket":
            head_dia = data["socket_head_dia"]
            head_h = data["socket_head_h"]
        elif head_type in ["pan", "button"]:
            head_dia = data["pan_head_dia"]
            head_h = data["pan_head_h"]
        else:
            raise ValueError(f"Unknown head type: {head_type}")

        drive = None
        if drive_type and "drive_size" in data:
            if drive_type == "hex":
                drive = HexDrive(across_flats=data["drive_size"], depth=data["drive_depth"])
            elif drive_type == "phillips":
                drive = PhillipsDrive(diameter=data["drive_size"] * 1.5, width=data["drive_size"] * 0.4, depth=data["drive_depth"])
            elif drive_type == "slotted":
                drive = SlottedDrive(length=head_dia * 0.8, width=1.0, depth=data["drive_depth"] * 0.8)
            elif drive_type == "torx":
                if "torx_size" in data:
                    drive = TorxDrive.from_size(data["torx_size"])
                else:
                    raise ValueError(f"Torx drive requested but no 'torx_size' defined for {size}")

        return cls(
            length=length,
            major_diameter=data["major"],
            head_diameter=head_dia,
            head_height=head_h,
            clearance_diameter=data["clearance"],
            tap_diameter=data["tap"],
            head_type=head_type,
            drive_type=drive_type,
            head_angle=90.0,
            drive=drive
        )

    @property
    def solid(self) -> Solid:
        """Generates the positive physical model of the metric screw."""
        bd = require_build123d("MetricMachineScrew")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        shaft = Solid.from_native(
            bd.Pos(0.0, 0.0, -self.length)
            * bd.Cylinder(radius=self.major_diameter / 2.0, height=self.length, align=align)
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
            res = shaft.union(head)
            if self.drive is not None:
                res = res.cut(self.drive.to_cutter())
            return res

        head_shape = bd.Cylinder(
            radius=self.head_diameter / 2.0,
            height=self.head_height,
            align=align,
        )
        if self.head_type in ["pan", "button"]:
            try:
                top_edges = head_shape.edges().filter_by_position(
                    bd.Axis.Z, self.head_height - 1e-6, self.head_height + 1e-6
                )
                head_shape = head_shape.fillet(self.head_height * 0.4, top_edges)
            except Exception:
                pass
        head = Solid.from_native(head_shape)
        if self.drive is not None:
            head = head.cut(
                self.drive.to_cutter().translate((0.0, 0.0, self.head_height))
            )
        return shaft.union(head)

    def to_cutter(self, profile: ProfileSpec = None, fit: str = "clearance") -> Solid:
        """Generates a boolean subtraction tool (cutter) for this metric screw.

        :param profile: Optional :class:`ToleranceProfile`, profile name
            string, or ``None`` (resolved via :func:`resolve_profile`).
            Forwarded to the underlying :class:`CounterboreHole` which reads
            ``profile.free.radial`` (shaft inflation) and
            ``profile.free.axial`` (head recess depth).
        :param fit: ``"clearance"``, ``"tap"``, or ``"interference"`` —
            selects the shaft diameter from the constructor data per
            Round 4 Q3 (call-site fit; constructor stays catalog-neutral).
        """
        # Determine the target shaft diameter based on fit
        if fit == "clearance":
            shaft_dia = self.clearance_diameter
        elif fit == "tap":
            shaft_dia = self.tap_diameter
        elif fit == "interference":
            shaft_dia = self.major_diameter - 0.2  # Match previous: (major/2 - 0.1)*2
        else:
            raise ValueError(f"Unknown fit: {fit}")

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
        """Show three M3-10 screws: socket/hex, flat/phillips, pan/torx."""
        screw1 = cls.from_size("M3", length=10, head_type="socket", drive_type="hex")
        screw2 = cls.from_size("M3", length=10, head_type="flat", drive_type="phillips")
        screw3 = cls.from_size("M3", length=10, head_type="pan", drive_type="torx")
        return [
            (screw1.solid.translate((-5, 0, 0)), "Socket (Hex)",     "royalblue"),
            (screw2.solid.translate(( 5, 0, 0)), "Flat (Phillips)",  "gold"),
            (screw3.solid.translate(( 0,-5, 0)), "Pan (Torx)",       "tomato"),
        ]
