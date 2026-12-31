# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.screws._thread_helpers import (
    build_threaded_screw_cutter,
    build_threaded_shaft,
    validate_thread_kwargs,
)
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece

SET_SCREW_SIZES = {
    "M2":   {"major": 2.0,  "pitch": 0.4,  "tap": 1.6,  "clearance": 2.2},
    "M2.5": {"major": 2.5,  "pitch": 0.45, "tap": 2.1,  "clearance": 2.7},
    "M3":   {"major": 3.0,  "pitch": 0.5,  "tap": 2.5,  "clearance": 3.2},
    "M4":   {"major": 4.0,  "pitch": 0.7,  "tap": 3.3,  "clearance": 4.3},
    "M5":   {"major": 5.0,  "pitch": 0.8,  "tap": 4.2,  "clearance": 5.3},
    "M6":   {"major": 6.0,  "pitch": 1.0,  "tap": 5.0,  "clearance": 6.6},
    "M8":   {"major": 8.0,  "pitch": 1.25, "tap": 6.8,  "clearance": 9.0},
    "M10":  {"major": 10.0, "pitch": 1.5,  "tap": 8.5,  "clearance": 11.0},
    "M12":  {"major": 12.0, "pitch": 1.75, "tap": 10.2, "clearance": 13.5},
}


class SetScrew:
    """Headless grub / set screws for trapping shafts or locking gears.

    By default (``render_threads=False``), builds a fast smooth cylinder.
    Pass ``render_threads=True`` (with ``pitch`` — auto-filled by
    :meth:`from_size`) to generate world-``Z = 0`` phase-registered 3D helical
    threads via :class:`~vibe_cading.mechanical.threads.ScrewThread`.
    ``external_clearance`` (radial thread shrink in mm) takes effect only when
    ``render_threads=True``.
    """
    def __init__(
        self,
        length: float,
        major_diameter: float,
        clearance_diameter: float,
        tap_diameter: float,
        drive_type: Literal["hex", "slotted", "torx"] = "hex",
        pitch: float | None = None,
        render_threads: bool = False,
        external_clearance: float = 0.0,
    ):
        self.length = float(length)
        self.major_diameter = float(major_diameter)
        self.clearance_diameter = float(clearance_diameter)
        self.tap_diameter = float(tap_diameter)
        self.drive_type = drive_type
        self.pitch, _, self.external_clearance = validate_thread_kwargs(
            major_diameter=self.major_diameter,
            pitch=pitch,
            render_threads=render_threads,
            external_clearance=external_clearance,
        )
        self.render_threads = render_threads

    @classmethod
    def from_size(
        cls,
        size: Literal["M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12"],
        length: float,
        drive_type: Literal["hex", "slotted", "torx"] = "hex",
        pitch: float | None = None,
        render_threads: bool = False,
        external_clearance: float = 0.0,
    ) -> "SetScrew":
        size = size.upper()
        if size not in SET_SCREW_SIZES:
            raise ValueError(f"Unsupported grub screw size: {size}. Available: {list(SET_SCREW_SIZES.keys())}")
        data = SET_SCREW_SIZES[size]
        resolved_pitch = data["pitch"] if pitch is None else pitch
        return cls(
            length=length,
            major_diameter=data["major"],
            clearance_diameter=data["clearance"],
            tap_diameter=data["tap"],
            drive_type=drive_type,
            pitch=resolved_pitch,
            render_threads=render_threads,
            external_clearance=external_clearance,
        )

    @property
    def solid(self) -> Solid:
        if self.render_threads:
            return build_threaded_shaft(
                major_diameter=self.major_diameter,
                pitch=self.pitch,
                z_bot=-self.length,
                z_top=0.0,
                chamfer_bot=True,
                chamfer_top=True,
                flat_sides=0.0,
                external_clearance=self.external_clearance,
            )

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
            Forwarded to the underlying :class:`ClearanceHole` (or
            :class:`ScrewThread` when ``fit="threaded"``).
        :param fit: ``"clearance"`` (loose), ``"tap"`` (tight, threaded
            into plastic), or ``"threaded"`` (phase-registered 3D internal
            thread bore; requires ``pitch``). ``SetScrew`` has no head, so
            ``"interference"`` is not supported (raises ``ValueError``).
        """
        if fit == "threaded":
            return build_threaded_screw_cutter(
                major_diameter=self.major_diameter,
                pitch=self.pitch,
                length=self.length,
                profile=profile,
            )

        if fit == "tap":
            shaft_dia = self.tap_diameter
        elif fit == "clearance":
            shaft_dia = self.clearance_diameter
        else:
            raise ValueError(
                f"SetScrew to_cutter fit must be 'tap', 'clearance', or 'threaded', got {fit!r}"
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
