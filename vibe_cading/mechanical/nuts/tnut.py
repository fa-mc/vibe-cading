# SPDX-License-Identifier: Apache-2.0

"""
Hammer T-Nuts (often used for aluminium 2020/3030 extrusions).
"""
from __future__ import annotations

from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece

class TNut:
    """Standard sliding/hammer T-Nut for 2020 V-Slot Aluminum Extrusions."""
    DIMENSIONS = {
        "M3": {"thread_diameter": 3.0, "length": 10.0, "width": 6.0, "thickness": 4.0, "step_width": 4.0, "step_height": 1.5},
        "M4": {"thread_diameter": 4.0, "length": 10.0, "width": 6.0, "thickness": 4.0, "step_width": 4.0, "step_height": 1.5},
        "M5": {"thread_diameter": 5.0, "length": 10.0, "width": 6.0, "thickness": 4.0, "step_width": 4.0, "step_height": 1.5},
    }

    def __init__(self, length: float, width: float, thickness: float, step_width: float, step_height: float, thread_diameter: float = 0.0):
        self.length = float(length)
        self.width = float(width)
        self.thickness = float(thickness)
        self.step_width = float(step_width)
        self.step_height = float(step_height)
        self.thread_diameter = float(thread_diameter)
        self.base_thickness = self.thickness - self.step_height

    @classmethod
    def from_size(cls, size: Literal["M3", "M4", "M5"]) -> "TNut":
        if size not in cls.DIMENSIONS:
            raise ValueError(f"Unknown T-nut size {size}. Supported: {list(cls.DIMENSIONS.keys())}")
        dims = cls.DIMENSIONS[size]
        return cls(
            length=dims["length"],
            width=dims["width"],
            thickness=dims["thickness"],
            step_width=dims["step_width"],
            step_height=dims["step_height"],
            thread_diameter=dims.get("thread_diameter", float(size[1:]))
        )

    @property
    def solid(self) -> Solid:
        bd = require_build123d("TNut")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        base = Solid.from_native(
            bd.Box(self.width, self.length, self.base_thickness, align=align)
        )
        step = Solid.from_native(
            bd.Pos(0.0, 0.0, self.base_thickness)
            * bd.Box(self.step_width, self.length, self.step_height, align=align)
        )
        solid = base.union(step)
        if self.thread_diameter > 0.0:
            hole_cutter = Solid.from_native(
                bd.Pos(0.0, 0.0, -1.0)
                * bd.Cylinder(
                    radius=self.thread_diameter / 2.0,
                    height=self.thickness + 2.0,
                    align=align,
                )
            )
            solid = solid.cut(hole_cutter)
        return solid

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Boolean-subtraction tool for trapping the T-nut.

        :param profile: Optional :class:`ToleranceProfile`, profile name
            string, or ``None`` (resolved via :func:`resolve_profile`).
            Reads ``profile.free.radial`` for the lateral pocket inflation
            and ``profile.free.axial`` for the depth inflation (per side).
        """
        bd = require_build123d("TNut.to_cutter")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        prof = resolve_profile(profile)
        radial_allowance = prof.free.radial
        depth_allowance = prof.free.axial
        w_allow = self.width + (radial_allowance * 2)
        l_allow = self.length + (radial_allowance * 2)
        step_w_allow = self.step_width + (radial_allowance * 2)
        base_h = self.base_thickness + (depth_allowance / 2)
        step_h = self.step_height + (depth_allowance / 2)
        base = Solid.from_native(bd.Box(w_allow, l_allow, base_h, align=align))
        step = Solid.from_native(
            bd.Pos(0.0, 0.0, base_h) * bd.Box(step_w_allow, l_allow, step_h, align=align)
        )
        return base.union(step)

    def to_captive_slot(self, slot_length: float, profile: ProfileSpec = None) -> Solid:
        """T-nut-specific extension: returns a captive sliding-slot cutter.

        Not part of :class:`NutProtocol` — it's a nut-family-specific
        convenience for trapping the T-nut into a sliding channel.
        """
        bd = require_build123d("TNut.to_captive_slot")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        prof = resolve_profile(profile)
        radial_allowance = prof.free.radial
        depth_allowance = prof.free.axial
        w_allow = self.width + (radial_allowance * 2)
        step_w_allow = self.step_width + (radial_allowance * 2)
        base_h = self.base_thickness + (depth_allowance / 2)
        step_h = self.step_height + (depth_allowance / 2)

        pocket = self.to_cutter(profile=prof)
        chan_base = Solid.from_native(
            bd.Pos(0.0, -slot_length / 2.0, 0.0)
            * bd.Box(w_allow, slot_length, base_h, align=align)
        )
        chan_step = Solid.from_native(
            bd.Pos(0.0, -slot_length / 2.0, base_h)
            * bd.Box(step_w_allow, slot_length, step_h, align=align)
        )
        return pocket.union(chan_base).union(chan_step)

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show an M4 T-nut beside its 15 mm captive-slot cutter."""
        tnut = cls.from_size("M4")
        return [
            (tnut.solid.translate((-10, 0, 0)),              "M4 TNut",       "royalblue"),
            (tnut.to_captive_slot(15).translate((10, 0, 0)), "Captive Slot",  "gold"),
        ]
