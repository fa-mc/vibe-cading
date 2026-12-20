# SPDX-License-Identifier: Apache-2.0

"""Standard Neodymium Magnets and pocket generators."""

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece


class DiscMagnet:
    """Standard Neodymium Disc Magnet.

    Parameters
    ----------
    diameter : float
        Outer diameter of the magnet.
    thickness : float
        Height/thickness of the disc.
    """
    def __init__(self, diameter: float, thickness: float) -> None:
        self.diameter = float(diameter)
        self.thickness = float(thickness)

    @property
    def solid(self) -> Solid:
        """The solid representing the standard magnet body."""
        bd = require_build123d("DiscMagnet")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        return Solid.from_native(
            bd.Cylinder(radius=self.diameter / 2.0, height=self.thickness, align=align)
        )

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Cutter tool for making a press-fit or glue-in pocket.

        Uses ``profile.slip.radial`` for extra radius and
        ``profile.slip.axial`` for extra depth to ensure a flush mount.
        """
        prof = resolve_profile(profile)
        radial_clearance = prof.slip.radial
        depth_clearance = prof.slip.axial
        bd = require_build123d("DiscMagnet.to_cutter")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        return Solid.from_native(
            bd.Cylinder(
                radius=(self.diameter / 2.0) + radial_clearance,
                height=self.thickness + depth_clearance,
                align=align,
            )
        )

    # --- Common Standards Presets ---

    @classmethod
    def d6x2(cls) -> "DiscMagnet":
        return cls(6.0, 2.0)

    @classmethod
    def d6x3(cls) -> "DiscMagnet":
        return cls(6.0, 3.0)

    @classmethod
    def d10x3(cls) -> "DiscMagnet":
        return cls(10.0, 3.0)

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a D6x3 disc and a B10x5x2 bar magnet, each with their pocket."""
        mag = cls.d6x3()
        b_mag = BarMagnet.b10x5x2()

        return [
            (mag.solid.translate((-10, 0, 0)),         "D6x3",         "silver"),
            (mag.to_cutter().translate((-10, 10, 0)),  "D6x3 Pocket",  "lightgray"),
            (b_mag.solid.translate((10, 0, 0)),        "B10x5x2",      "silver"),
            (b_mag.to_cutter().translate((10, 10, 0)), "B10x5 Pocket", "lightgray"),
        ]


class BarMagnet:
    """Standard Neodymium Bar Magnet.

    Parameters
    ----------
    length : float
        X-axis length.
    width : float
        Y-axis width.
    thickness : float
        Z-axis thickness/height.
    """
    def __init__(self, length: float, width: float, thickness: float) -> None:
        self.length = float(length)
        self.width = float(width)
        self.thickness = float(thickness)

    @property
    def solid(self) -> Solid:
        bd = require_build123d("BarMagnet")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        return Solid.from_native(bd.Box(self.length, self.width, self.thickness, align=align))

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Cutter for a glue-in pocket.

        Applies a uniform clearance (``profile.slip.radial``) around the X, Y
        profiles, and adds Z-depth (``profile.slip.axial``).
        """
        prof = resolve_profile(profile)
        clearance = prof.slip.radial
        z_clearance = prof.slip.axial
        bd = require_build123d("BarMagnet.to_cutter")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        return Solid.from_native(
            bd.Box(
                self.length + clearance * 2.0,
                self.width + clearance * 2.0,
                self.thickness + z_clearance,
                align=align,
            )
        )

    @classmethod
    def b10x5x2(cls) -> "BarMagnet":
        return cls(10.0, 5.0, 2.0)
