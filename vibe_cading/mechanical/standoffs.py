# SPDX-License-Identifier: Apache-2.0

"""
Hexagonal Standoffs / Spacers (standard PCB/electronics mounting hardware).
"""
from __future__ import annotations

from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece


class HexStandoff:
    """Standard Hexagonal Standoff (Spacer) used for mounting PCBs."""
    DIMENSIONS = {
        "M2": {"width_flats": 4.0, "nominal_diameter": 2.0},
        "M2.5": {"width_flats": 5.0, "nominal_diameter": 2.5},
        "M3": {"width_flats": 5.5, "nominal_diameter": 3.0},
        "M4": {"width_flats": 7.0, "nominal_diameter": 4.0},
        "4-40": {"width_flats": 4.76, "nominal_diameter": 2.8},
        "6-32": {"width_flats": 6.35, "nominal_diameter": 3.5},
    }

    def __init__(self, width_flats: float, length: float, nominal_diameter: float, type_: Literal["F-F", "M-F", "M-M"] = "F-F", thread_length: float = 6.0):
        self.width_flats = float(width_flats)
        self.length = float(length)
        self.nominal_diameter = float(nominal_diameter)
        self.type_ = type_.upper()
        self.thread_length = float(thread_length)
        self.radius = self.width_flats / 1.7320508075688772

    @classmethod
    def from_size(cls, size: Literal["M2", "M2.5", "M3", "M4", "4-40", "6-32"], length: float = 10.0, type_: Literal["F-F", "M-F", "M-M"] = "F-F", thread_length: float = 6.0) -> "HexStandoff":
        if size not in cls.DIMENSIONS:
            raise ValueError(f"Unknown standoff size {size}. Supported: {list(cls.DIMENSIONS.keys())}")
        dims = cls.DIMENSIONS[size]
        return cls(
            width_flats=dims["width_flats"],
            length=length,
            nominal_diameter=dims["nominal_diameter"],
            type_=type_,
            thread_length=thread_length
        )

    @property
    def solid(self) -> Solid:
        bd = require_build123d("HexStandoff")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XY):
                bd.RegularPolygon(
                    radius=self.radius, side_count=6, major_radius=True, rotation=0.0
                )
            bd.extrude(amount=self.length)

            if self.type_ in ("F-F", "M-F"):
                depth = self.length if self.type_ == "F-F" else self.length / 2.0
                z0 = self.length - depth - (1.0 if self.type_ == "F-F" else 0.0)
                bore_h = (self.length + 1.0) - z0
                with bd.Locations((0.0, 0.0, z0)):
                    bd.Cylinder(
                        radius=self.nominal_diameter / 2.0,
                        height=bore_h,
                        align=align,
                        mode=bd.Mode.SUBTRACT,
                    )

            if self.type_ in ("M-F", "M-M"):
                with bd.Locations((0.0, 0.0, -self.thread_length)):
                    bd.Cylinder(
                        radius=self.nominal_diameter / 2.0,
                        height=self.thread_length + 0.01,
                        align=align,
                    )

            if self.type_ == "M-M":
                with bd.Locations((0.0, 0.0, self.length - 0.01)):
                    bd.Cylinder(
                        radius=self.nominal_diameter / 2.0,
                        height=self.thread_length + 0.01,
                        align=align,
                    )

        return Solid.from_native(bp)

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Pocket cutter sized to slip-fit the standoff body.

        Tolerances are pulled from the supplied ``profile`` (or the
        env-configured default).  The ``free`` grade carries the radial
        and axial allowances since the standoff is intended as a loose
        clearance fit.
        """
        prof = resolve_profile(profile)
        radial_allowance = prof.free.radial
        depth_allowance = prof.free.axial
        r = self.radius + radial_allowance
        bd = require_build123d("HexStandoff.to_cutter")
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XY):
                bd.RegularPolygon(
                    radius=r, side_count=6, major_radius=True, rotation=0.0
                )
            bd.extrude(amount=self.length + depth_allowance)
        return Solid.from_native(bp)

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show an M3 15 mm F-F standoff next to an M3 15 mm M-F standoff."""
        ff = cls.from_size("M3", 15, "F-F")
        mf = cls.from_size("M3", 15, "M-F", thread_length=6.0)
        return [
            (ff.solid.translate((-10, 0, 0)), "M3 15mm F-F", "royalblue"),
            (mf.solid.translate(( 10, 0, 0)), "M3 15mm M-F", "gold"),
        ]
