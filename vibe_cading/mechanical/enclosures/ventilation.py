# This file is part of vibe-cading.
#
# vibe-cading is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# vibe-cading is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

from __future__ import annotations

from dataclasses import dataclass
import math

import cadquery as cq

from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece


# Class-level overcut bake — through-hole pattern; the cutter extends
# this far past each face of the host plate so the boolean subtraction
# is reliable regardless of plate thickness.
_THROUGH_OVERCUT: float = 100.0


@dataclass
class HexVentilationGrille:
    """Parametric Hexagonal Ventilation Grille.

    Generates a matrix of hexagonal holes.  Through-hole cutter — the
    pattern punches through the host plate's full thickness with the
    class-level overcut.
    """
    width: float = 50.0
    length: float = 50.0
    thickness: float = 2.0
    hex_radius: float = 4.0   # Circumradius of the hexagon
    spacing: float = 2.0      # Material width between hexagons

    _THROUGH: bool = True

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a hex grille beside a slotted grille (50x50 each, side-by-side)."""
        hex_grille = cls(hex_radius=4.0, spacing=2.0)
        slot_grille = SlottedVentilationGrille(
            width=50, length=50, slot_width=3, slot_length=35, spacing=3
        )
        return [
            (hex_grille.solid, "Hex Grille", "steelblue"),
            (slot_grille.solid.translate((60, 0, 0)), "Slotted Grille", "khaki"),
        ]

    @property
    def solid(self) -> Solid:
        """Solid rectangular plate with hexagonal vent holes punched through.

        Centred on the origin at Z=0, extruding upwards.
        """
        base = Solid.from_native(
            cq.Workplane("XY").box(
                self.width, self.length, self.thickness, centered=(True, True, False)
            )
        )
        return base.cut(self.to_cutter())

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Subtractive cutter geometry for the hexagonal hole pattern.

        Through-hole cutter — extends symmetrically in Z by
        ``_THROUGH_OVERCUT`` to guarantee clean boolean cuts past both
        host faces.

        :param profile: Validated via :func:`resolve_profile` for
            ``CutterProtocol`` conformance; pattern dimensions are fully
            constructor-driven.
        """
        resolve_profile(profile)
        thickness = self.thickness
        overcut = _THROUGH_OVERCUT  # baked per-class (_THROUGH = True)

        # Hex grid step distances.  Pointed-top hex: horizontal distance
        # between centres = 2 * apothem + spacing, where
        # apothem = hex_radius * cos(30°).
        apothem = self.hex_radius * math.cos(math.radians(30))
        dx = 2 * apothem + self.spacing
        dy = 1.5 * self.hex_radius + self.spacing * math.cos(math.radians(30))

        cols = int(self.width / dx) + 1
        rows = int(self.length / dy) + 1

        # Generate the centre points for the hexagons
        pts = []
        for r in range(-rows, rows + 1):
            for c in range(-cols, cols + 1):
                # Offset every other row by half a dx
                x_offset = (dx / 2) if r % 2 != 0 else 0
                x = c * dx + x_offset
                y = r * dy

                # Check if the hex (roughly) fits within the requested width/length bounds
                if abs(x) < (self.width / 2) - self.hex_radius and abs(y) < (self.length / 2) - self.hex_radius:
                    pts.append((x, y))

        if not pts:
            return Solid.empty()

        cutter = (
            cq.Workplane("XY")
            .workplane(offset=-overcut)
            .pushPoints(pts)
            .polygon(6, self.hex_radius * 2)  # polygon takes circumdiameter
            .extrude(thickness + 2 * overcut)
        )
        return Solid.from_native(cutter)


@dataclass
class SlottedVentilationGrille:
    """Parametric Slotted Ventilation Grille.

    Generates a series of elongated slot holes.  Through-hole cutter.
    """
    width: float = 50.0
    length: float = 50.0
    thickness: float = 2.0
    slot_width: float = 3.0   # Width of each slot (X)
    slot_length: float = 40.0  # Length of each slot (Y)
    spacing: float = 3.0      # Material width between slots

    _THROUGH: bool = True

    @property
    def solid(self) -> Solid:
        """Solid rectangular plate with slotted vent holes cut out of it.

        Centres the plate on the origin at Z=0, extruding upwards.
        """
        base = Solid.from_native(
            cq.Workplane("XY").box(
                self.width, self.length, self.thickness, centered=(True, True, False)
            )
        )
        return base.cut(self.to_cutter())

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Subtractive cutter geometry for the slotted hole pattern.

        Through-hole cutter — extends symmetrically in Z by
        ``_THROUGH_OVERCUT``.

        :param profile: Validated via :func:`resolve_profile` for
            ``CutterProtocol`` conformance; pattern dimensions are fully
            constructor-driven.
        """
        resolve_profile(profile)
        thickness = self.thickness
        overcut = _THROUGH_OVERCUT

        dx = self.slot_width + self.spacing
        cols = int(self.width / dx)

        pts = []
        for c in range(-cols, cols + 1):
            x = c * dx
            if abs(x) < (self.width / 2) - self.slot_width:
                pts.append((x, 0))

        if not pts:
            return Solid.empty()

        cutter = (
            cq.Workplane("XY")
            .workplane(offset=-overcut)
            .pushPoints(pts)
            .slot2D(self.slot_length, self.slot_width)
            .extrude(thickness + 2 * overcut)
        )
        return Solid.from_native(cutter)
