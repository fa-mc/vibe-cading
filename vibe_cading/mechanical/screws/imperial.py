# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.screws.constants import IMPERIAL_SIZES
from vibe_cading.print_settings import ProfileSpec, resolve_profile

class ImperialMachineScrew:
    """Standard Unified Thread Standard (UTS) Imperial machine screws."""
    def __init__(
        self,
        length: float,
        major_diameter: float,
        head_diameter: float,
        head_height: float,
        head_type: Literal["socket", "flat", "pan"] = "socket",
        drive_type: Literal["hex", "phillips", "slotted", "torx"] = "hex",
        head_angle: float = 82.0
    ):
        self.length = float(length)
        self.major_diameter = float(major_diameter)
        self.head_diameter = float(head_diameter)
        self.head_height = float(head_height)
        self.head_type = head_type.lower()
        self.drive_type = drive_type
        self.head_angle = float(head_angle)

    @classmethod
    def from_size(cls, size: Literal["4-40", "6-32", "8-32", "10-24", "1/4-20"], length: float, head_type: Literal["socket", "flat", "pan"] = "socket", drive_type: Literal["hex", "phillips", "slotted", "torx"] = "hex") -> "ImperialMachineScrew":
        size = size.lower()
        if size not in IMPERIAL_SIZES:
            raise ValueError(f"Unsupported imperial size: {size}. Available: {list(IMPERIAL_SIZES.keys())}")
        
        data = IMPERIAL_SIZES[size]
        head_type = head_type.lower()

        if head_type == "flat":
            head_dia = data["flat_head_dia"]
            head_h = data["flat_head_h"]
            head_angle = 82.0
        elif head_type == "socket":
            head_dia = data["socket_head_dia"]
            head_h = data["socket_head_h"]
            head_angle = 82.0
        elif head_type in ["pan", "button"]:
            head_dia = data["pan_head_dia"]
            head_h = data["pan_head_h"]
            head_angle = 82.0
        else:
            raise ValueError(f"Unsupported head type: {head_type}. Choose 'socket', 'flat', or 'pan'.")

        return cls(
            length=length,
            major_diameter=data["major_dia"],
            head_diameter=head_dia,
            head_height=head_h,
            head_type=head_type,
            drive_type=drive_type,
            head_angle=head_angle
        )

    @property
    def solid(self) -> Solid:
        bd = require_build123d("ImperialMachineScrew")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        r_head = self.head_diameter / 2.0
        r_major = self.major_diameter / 2.0

        if self.head_type == "flat":
            head = Solid.from_native(
                bd.Pos(0.0, 0.0, -self.head_height)
                * bd.Cone(
                    bottom_radius=r_major,
                    top_radius=r_head,
                    height=self.head_height,
                    align=align,
                )
            )
        elif self.head_type == "socket":
            head = Solid.from_native(
                bd.Cylinder(radius=r_head, height=self.head_height, align=align)
            )
        else:
            # pan / button
            head_cyl = Solid.from_native(
                bd.Cylinder(radius=r_head, height=self.head_height - 0.5, align=align)
            )
            comp = Solid.from_native(
                bd.Pos(0.0, 0.0, self.head_height - 0.5)
                * bd.Cone(
                    bottom_radius=r_head,
                    top_radius=self.head_diameter / 3.0,
                    height=0.5,
                    align=align,
                )
            )
            head = head_cyl.union(comp)

        shaft_z = -self.head_height if self.head_type == "flat" else 0.0
        shaft_len = self.length - self.head_height if self.head_type == "flat" else self.length
        shaft = Solid.from_native(
            bd.Pos(0.0, 0.0, shaft_z - shaft_len)
            * bd.Cylinder(radius=r_major, height=shaft_len, align=align)
        )

        return head.union(shaft)

    def to_cutter(self, profile: ProfileSpec = None, fit: str = "clearance") -> Solid:
        """Boolean-subtraction tool for the imperial machine screw.

        :param profile: Optional :class:`ToleranceProfile`, profile name
            string, or ``None`` (resolved via :func:`resolve_profile`).
            Forwarded to the underlying :class:`CounterboreHole`.
        :param fit: ``"clearance"`` (free-pass), ``"tap"`` (tight,
            tapped), or ``"interference"`` (press fit).  Imperial sizes
            don't ship explicit clearance / tap drill data so we derive
            them from the major diameter with empirical per-side offsets
            (preserving the pre-Phase-5 ``+0.15`` / ``-0.15`` / ``-0.3``
            literals).
        """
        if fit == "clearance":
            shaft_dia = self.major_diameter + 0.30  # +0.15 per side
        elif fit == "tap":
            shaft_dia = self.major_diameter - 0.30  # -0.15 per side
        elif fit == "interference":
            shaft_dia = self.major_diameter - 0.60  # -0.30 per side
        else:
            raise ValueError(
                f"ImperialMachineScrew to_cutter fit must be 'clearance', "
                f"'tap', or 'interference', got {fit!r}"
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

