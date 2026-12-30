# SPDX-License-Identifier: Apache-2.0

"""Fastener drive geometry cutters.

The drives subtree conforms structurally to
:class:`vibe_cading.protocols.FastenerDrive` (a sub-protocol of
:class:`vibe_cading.protocols.CutterProtocol`) — each concrete class
exposes ``to_cutter(profile=None)`` returning a backend-neutral
:class:`~vibe_cading.geometry.Solid` boolean-subtraction cutter sized for
one of the standard drive recesses (Hex, Slotted, Phillips, Torx).
"""

from __future__ import annotations

import math
from typing import Any, Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec
from vibe_cading.protocols import FastenerDrive

__all__ = [
    "FastenerDrive",
    "HexDrive",
    "SlottedDrive",
    "PhillipsDrive",
    "TorxDrive",
]


# Class-level entry overcut for drive recess cutters.  All drive cutters
# are blind (the recess has a defined floor at -depth), but the entry
# face at Z=0 is overcut by 0.1 mm so the cutter cleanly clears the
# fastener head's external face.  100 mm is unnecessary here — a 0.1 mm
# overcut suffices because callers always translate the cutter to sit
# at the head's external face precisely.
_DRIVE_ENTRY_OVERCUT: float = 0.1


def _taper_extrude_face(face: Any, depth_z: float, taper_deg: float) -> Any:
    """Taper-extrude a ``build123d.Face`` along Z via OCCT ``LocOpe_DPrism``.

    ``build123d.extrude(..., taper=...)`` fails on cross/star faces with
    ``RuntimeError: Unexpected result type`` in ``offset_2d``; calling
    ``LocOpe_DPrism`` directly matches CadQuery's tapered prism geometry.
    """
    from OCP.LocOpe import LocOpe_DPrism

    bd = require_build123d("drives._taper_extrude_face")
    direction = 1.0 if depth_z >= 0.0 else -1.0
    taper_rad = math.radians(taper_deg)
    prism = LocOpe_DPrism(
        face.wrapped,
        (direction * abs(depth_z)) / math.cos(taper_rad),
        direction * taper_rad,
    )
    return bd.Shape(prism.Shape())


class HexDrive:
    """Standard hexagon socket drive (e.g. for Allen bolts)."""

    _THROUGH: bool = False  # blind cutter with bounded entry overcut

    def __init__(self, across_flats: float, depth: float):
        self.across_flats = across_flats
        self.depth = depth

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Return a hex socket recess cutter extending in -Z from above Z=0.

        :param profile: Currently unused — drive dimensions are
            constructor-driven.  Accepted to satisfy ``FastenerDrive`` /
            ``CutterProtocol``.
        """
        bd = require_build123d("HexDrive.to_cutter")
        radius = self.across_flats / (2.0 * math.cos(math.radians(30)))
        face = bd.Pos(0.0, 0.0, _DRIVE_ENTRY_OVERCUT) * bd.Face(
            bd.RegularPolygon(radius=radius, side_count=6, rotation=0.0).wire()
        )
        return Solid.from_native(
            bd.extrude(face, amount=-(self.depth + _DRIVE_ENTRY_OVERCUT))
        )


class SlottedDrive:
    """Standard flat-head slotted drive."""

    _THROUGH: bool = False

    def __init__(self, length: float, width: float, depth: float):
        self.length = length
        self.width = width
        self.depth = depth

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Return a slotted recess cutter extending in -Z from above Z=0.

        :param profile: Currently unused — drive dimensions are
            constructor-driven.  Accepted to satisfy ``FastenerDrive`` /
            ``CutterProtocol``.
        """
        bd = require_build123d("SlottedDrive.to_cutter")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        return Solid.from_native(
            bd.Pos(0.0, 0.0, -self.depth)
            * bd.Box(
                self.length + 0.2,  # +0.2 length for slight X overcut
                self.width,
                self.depth + _DRIVE_ENTRY_OVERCUT,
                align=align,
            )
        )


class PhillipsDrive:
    """Realistic cross-shaped Phillips drive based on standardized PH profiles.

    Constructed by unioning tapered rectangles and a central cone for a
    correct pocket.
    """

    _THROUGH: bool = False

    # ISO Phillips standard approximations (diameter, width, depth)
    PH_SIZES = {
        "PH00": (2.0, 0.6, 1.0),
        "PH0":  (3.0, 0.8, 1.5),
        "PH1":  (4.5, 1.2, 2.5),
        "PH2":  (6.0, 1.5, 3.5),
        "PH3":  (8.0, 2.0, 5.0),
    }

    def __init__(self, diameter: float, width: float, depth: float):
        self.diameter = diameter
        self.width = width
        self.depth = depth

    @classmethod
    def from_size(cls, size: Literal["PH00", "PH0", "PH1", "PH2", "PH3"]) -> "PhillipsDrive":
        """Instantiate a Phillips drive cutter based on industry standard (e.g. 'PH1', 'PH2')."""
        size = size.upper()
        if size not in cls.PH_SIZES:
            raise ValueError(f"Unknown Phillips size: {size}. Available sizes: {list(cls.PH_SIZES.keys())}")
        d, w, h = cls.PH_SIZES[size]
        return cls(diameter=d, width=w, depth=h)

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Return a tapered cross Phillips recess cutter extending in -Z.

        :param profile: Currently unused — drive dimensions are
            constructor-driven.  Accepted to satisfy ``FastenerDrive`` /
            ``CutterProtocol``.
        """
        bd = require_build123d("PhillipsDrive.to_cutter")
        depth_val = -(self.depth + _DRIVE_ENTRY_OVERCUT)
        t_ang = 20.0  # 20-degree taper (close to ISO 53° total included angle)

        # Tapered rectangles + central support avoid intersecting tapered 2D wires.
        arm1_face = bd.Pos(0.0, 0.0, _DRIVE_ENTRY_OVERCUT) * bd.Rectangle(
            self.diameter, self.width
        ).face()
        arm2_face = bd.Pos(0.0, 0.0, _DRIVE_ENTRY_OVERCUT) * bd.Rectangle(
            self.width, self.diameter
        ).face()
        center_face = bd.Pos(0.0, 0.0, _DRIVE_ENTRY_OVERCUT) * bd.Circle(
            self.width * 0.8
        ).face()

        arm1 = Solid.from_native(_taper_extrude_face(arm1_face, depth_val, t_ang))
        arm2 = Solid.from_native(_taper_extrude_face(arm2_face, depth_val, t_ang))
        center = Solid.from_native(_taper_extrude_face(center_face, depth_val, t_ang))
        return arm1.union(arm2).union(center)


class TorxDrive:
    """Torx (6-point star) drive geometry for socket head screws.

    Standard sizes follow ISO 10664 / DIN 3391 specifications.
    Modeled as a 6-pointed star with tapered extrusion (8 degrees).
    """

    _THROUGH: bool = False

    # Standard Torx sizes: name -> (point-to-point diameter mm, depth mm)
    TORX_SIZES = {
        "T5":  (1.42, 1.0),
        "T6":  (1.70, 1.2),
        "T8":  (2.31, 1.6),
        "T10": (2.74, 2.0),
        "T15": (3.27, 2.3),
        "T20": (3.86, 2.5),
        "T25": (4.43, 3.0),
        "T30": (5.52, 3.5),
        "T40": (6.65, 4.0),
        "T50": (8.83, 4.8),
        "T55": (11.22, 5.5),
    }

    def __init__(self, point_to_point_diameter: float, depth: float, taper_angle: float = 8.0):
        self.point_to_point_diameter = float(point_to_point_diameter)
        self.depth = float(depth)
        self.taper_angle = float(taper_angle)

    @classmethod
    def from_size(
        cls,
        size: Literal["T5", "T6", "T8", "T10", "T15", "T20", "T25", "T30", "T40", "T50", "T55"],
    ) -> "TorxDrive":
        size = size.upper()
        if size not in cls.TORX_SIZES:
            raise ValueError(f"Unknown Torx size: {size}. Available sizes: {list(cls.TORX_SIZES.keys())}")
        diameter, depth = cls.TORX_SIZES[size]
        return cls(point_to_point_diameter=diameter, depth=depth)

    def _build_star_profile(self) -> list:
        points = []
        radius_outer = self.point_to_point_diameter / 2.0
        radius_inner = radius_outer * 0.7  # inner valley

        for i in range(12):
            angle_deg = i * 30.0
            angle_rad = math.radians(angle_deg)
            r = radius_outer if i % 2 == 0 else radius_inner
            x = r * math.cos(angle_rad)
            y = r * math.sin(angle_rad)
            points.append((x, y))
        return points

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Return a tapered 6-point Torx recess cutter extending in -Z.

        :param profile: Currently unused — drive dimensions are
            constructor-driven.  Accepted to satisfy ``FastenerDrive`` /
            ``CutterProtocol``.
        """
        bd = require_build123d("TorxDrive.to_cutter")
        pts = [(x, y, _DRIVE_ENTRY_OVERCUT) for x, y in self._build_star_profile()]
        face = bd.Face(bd.Wire.make_polygon(pts, close=True))
        depth_val = -(self.depth + _DRIVE_ENTRY_OVERCUT)
        return Solid.from_native(_taper_extrude_face(face, depth_val, self.taper_angle))
