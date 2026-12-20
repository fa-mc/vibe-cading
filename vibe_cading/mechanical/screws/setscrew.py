# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece

SET_SCREW_SIZES = {
    "M2": {"major": 2.0, "tap": 1.6, "clearance": 2.2},
    "M2.5": {"major": 2.5, "tap": 2.1, "clearance": 2.7},
    "M3": {"major": 3.0, "tap": 2.5, "clearance": 3.2},
    "M4": {"major": 4.0, "tap": 3.3, "clearance": 4.3},
    "M5": {"major": 5.0, "tap": 4.2, "clearance": 5.3},
}

class SetScrew:
    """
    Headless grub screws / set screws typically used for trapping shafts or locking gears.
    """
    def __init__(
        self,
        length: float,
        major_diameter: float,
        clearance_diameter: float,
        tap_diameter: float,
        drive_type: Literal["hex", "slotted", "torx"] = "hex"
    ):
        self.length = float(length)
        self.major_diameter = float(major_diameter)
        self.clearance_diameter = float(clearance_diameter)
        self.tap_diameter = float(tap_diameter)
        self.drive_type = drive_type

    @classmethod
    def from_size(cls, size: Literal["M2", "M2.5", "M3", "M4", "M5"], length: float, drive_type: Literal["hex", "slotted", "torx"] = "hex") -> "SetScrew":
        size = size.upper()
        if size not in SET_SCREW_SIZES:
            raise ValueError(f"Unsupported grub screw size: {size}. Available: {list(SET_SCREW_SIZES.keys())}")
        data = SET_SCREW_SIZES[size]
        return cls(
            length=length,
            major_diameter=data["major"],
            clearance_diameter=data["clearance"],
            tap_diameter=data["tap"],
            drive_type=drive_type
        )

    @property
    def solid(self) -> Solid:
        bd = require_build123d("SetScrew")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        return Solid.from_native(
            bd.Pos(0.0, 0.0, -self.length)
            * bd.Cylinder(
                radius=self.major_diameter / 2.0,
                height=self.length,
                align=align,
            )
        )

    def to_cutter(self, profile: ProfileSpec = None, fit: str = "clearance") -> Solid:
        """Boolean-subtraction tool for trapping the headless set screw.

        :param profile: Optional :class:`ToleranceProfile`, profile name
            string, or ``None`` (resolved via :func:`resolve_profile`).
            Forwarded to the underlying :class:`ClearanceHole`, which reads
            ``profile.free.radial`` for the bore inflation.
        :param fit: ``"clearance"`` (loose) or ``"tap"`` (tight, threaded
            into plastic) — selects the bore from the constructor data.
            ``SetScrew`` has no head, so ``"interference"`` is not
            supported (raises ``ValueError``).
        """
        if fit == "tap":
            shaft_dia = self.tap_diameter
        elif fit == "clearance":
            shaft_dia = self.clearance_diameter
        else:
            raise ValueError(
                f"SetScrew to_cutter fit must be 'tap' or 'clearance', got {fit!r}"
            )

        from vibe_cading.mechanical.holes import ClearanceHole
        prof = resolve_profile(profile)
        hole = ClearanceHole(
            diameter=shaft_dia,
            depth=self.length,
            profile=prof,
        )
        return Solid.from_native(hole.to_cutter())

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show an M3 grub screw beside its tap cutter."""
        grub = cls.from_size("M3", 4)
        return [
            (grub.solid.translate((-5, 0, 0)),               "M3 Grub",    "royalblue"),
            (grub.to_cutter(fit="tap").translate((5, 0, 0)), "Tap Cutter", "gold"),
        ]
