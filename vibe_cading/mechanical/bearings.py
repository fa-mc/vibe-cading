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

"""Parametric ball bearings with configurable fit-grade clearances."""

from __future__ import annotations

from typing import Literal, get_args

import cadquery as cq

from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece

# Single source of truth for outer_pocket()'s `fit` param -- reused for both
# the type annotation and runtime validation so the two can't drift apart.
_FitGradeName = Literal["press", "free", "slip"]

# MR85-2RS standard dimensions -- the single source of truth for the whole
# vibe_cading.rc.* hex-hub family (FreespinHexHub, HexHubNut,
# BearingHexHousing), which previously each defined their own copy.
MR85_ID = 5.0  # mm -- inner (shaft) diameter
MR85_OD = 8.0  # mm -- outer diameter
MR85_W = 2.5   # mm -- axial width


class Bearing:
    """Parametric radial ball bearing.

    Generates representations of standard bearings and provides
    subtractive cutter tools to create housing pockets with
    appropriate clearances for 3D printed press-fits.

    Implements :class:`~vibe_cading.protocols.PartProtocol` (``.solid -> Solid``)
    and deliberately exposes a **multi-cutter API** (:meth:`outer_pocket`,
    :meth:`shaft_cutter`) outside single-cutter
    :class:`~vibe_cading.protocols.CutterProtocol` because a bearing has two
    distinct mating interfaces (outer housing bore and inner shaft pass-through).

    Parameters
    ----------
    inner_diameter : float
        Inside diameter (shaft hole size).
    outer_diameter : float
        Outside diameter.
    thickness : float
        Axial width of the bearing.
    flange_diameter : float | None
        Outside diameter of the flange (if it is a flanged bearing).
    flange_thickness : float | None
        Thickness of the flange.
    """
    def __init__(
        self,
        inner_diameter: float,
        outer_diameter: float,
        thickness: float,
        flange_diameter: float | None = None,
        flange_thickness: float | None = None,
    ) -> None:
        self.inner_diameter = float(inner_diameter)
        self.outer_diameter = float(outer_diameter)
        self.thickness = float(thickness)
        self.flange_diameter = float(flange_diameter) if flange_diameter else None
        self.flange_thickness = float(flange_thickness) if flange_thickness else None
        self._solid: Solid = self._build()

    def _build(self) -> Solid:
        b = (
            cq.Workplane("XY")
            .circle(self.outer_diameter / 2.0)
            .circle(self.inner_diameter / 2.0)
            .extrude(self.thickness)
        )
        if self.flange_diameter and self.flange_thickness:
            flange = (
                cq.Workplane("XY")
                .circle(self.flange_diameter / 2.0)
                .circle(self.inner_diameter / 2.0)
                .extrude(self.flange_thickness)
            )
            b = b.union(flange)
        return Solid.from_native(b)

    @property
    def solid(self) -> Solid:
        """The solid representing the exact bearing geometry."""
        return self._solid

    def outer_pocket(
        self, profile: ProfileSpec = None, fit: _FitGradeName = "press"
    ) -> Solid:
        """Generates a cutter for burying the outer race into a printed housing.

        ``fit`` selects which fit grade of ``profile`` supplies the radial
        and axial allowance — ``"press"`` (default, permanent/non-serviceable
        seating) or ``"free"`` (drop-in/pop-out by hand, e.g. a user-
        replaceable bearing). Defaults to ``"press"`` to preserve every
        existing caller's behavior unchanged.
        """
        prof = resolve_profile(profile)
        allowed_fits = get_args(_FitGradeName)
        if fit not in allowed_fits:
            raise ValueError(f"unknown fit {fit!r}; expected one of {allowed_fits}")
        grade = getattr(prof, fit)
        radial_clearance = grade.radial
        depth_clearance = grade.axial
        p = (
            cq.Workplane("XY")
            .circle((self.outer_diameter / 2.0) + radial_clearance)
            .extrude(self.thickness + depth_clearance)
        )
        if self.flange_diameter and self.flange_thickness:
            flange = (
                cq.Workplane("XY")
                .circle((self.flange_diameter / 2.0) + radial_clearance)
                .extrude(self.flange_thickness + depth_clearance)
            )
            p = p.union(flange)
        return Solid.from_native(p)

    @staticmethod
    def blind_pocket_dims(
        outer_diameter: float,
        thickness: float,
        *,
        profile: ProfileSpec = None,
        fit: _FitGradeName = "free",
        proud_margin: float = 0.5,
    ) -> tuple[float, float]:
        """Diameter and depth (mm) for a *blind* bearing pocket -- sunk into
        one face only, as opposed to :meth:`outer_pocket`'s through-cut
        convention. Returns ``(diameter, depth)``.

        A static method (not an instance method) because the formula only
        needs a bearing's OD and width, not its full geometry (inner
        diameter, flange) -- callers that don't otherwise need a
        :class:`Bearing` instance (e.g. sizing a pocket from plain
        constructor floats) can call this without constructing one.

        ``diameter`` is ``outer_diameter`` plus the chosen fit grade's
        radial allowance (doubled, since ``radial`` is a half-extra
        allowance on radius). ``depth`` is ``thickness`` plus the fit
        grade's axial allowance plus a flat ``proud_margin`` -- not itself
        a fit-grade value -- so the bearing sits proud of the pocket's
        entry face rather than binding against the pocket floor, and can
        be pressed flush by hand. Set ``proud_margin=0.0`` for a pocket
        with no assembly headroom beyond the profile's own axial allowance.
        """
        prof = resolve_profile(profile)
        allowed_fits = get_args(_FitGradeName)
        if fit not in allowed_fits:
            raise ValueError(f"unknown fit {fit!r}; expected one of {allowed_fits}")
        grade = getattr(prof, fit)
        diameter = outer_diameter + 2.0 * grade.radial
        depth = thickness + grade.axial + proud_margin
        return diameter, depth

    def shaft_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Generates a basic inner cylinder to cut an axis hole through the housing
        so a shaft can freely pass through the bearing without binding.
        """
        prof = resolve_profile(profile)
        radial_clearance = prof.slip.radial
        return Solid.from_native(
            cq.Workplane("XY")
            .circle((self.inner_diameter / 2.0) + radial_clearance)
            .extrude(self.thickness * 2.0)  # Make it comfortably longer for generic through-cuts
            .translate((0, 0, -self.thickness / 2.0))
        )

    # --- Common Standards Presets ---

    @classmethod
    def b608(cls) -> "Bearing":
        """Skate bearing: 8x22x7mm"""
        return cls(8.0, 22.0, 7.0)

    @classmethod
    def b623(cls) -> "Bearing":
        """Common 3D printer bearing: 3x10x4mm"""
        return cls(3.0, 10.0, 4.0)

    @classmethod
    def f623(cls) -> "Bearing":
        """Flanged printer bearing: 3x10x4mm with 11.5x1mm flange"""
        return cls(3.0, 10.0, 4.0, flange_diameter=11.5, flange_thickness=1.0)

    @classmethod
    def b624(cls) -> "Bearing":
        """4x13x5mm"""
        return cls(4.0, 13.0, 5.0)

    @classmethod
    def b6702(cls) -> "Bearing":
        """Thin-section 15x21x4mm"""
        return cls(15.0, 21.0, 4.0)

    @classmethod
    def mr85(cls) -> "Bearing":
        """MR85-2RS: 5x8x2.5mm -- the vibe_cading.rc.* hex-hub family's bearing."""
        return cls(MR85_ID, MR85_OD, MR85_W)

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show an F623 bearing above a square housing with the pocket cut."""
        brg = cls.f623()
        pocket = brg.outer_pocket()

        # Example housing demonstrating the cut
        housing = Solid.from_native(cq.Workplane("XY").rect(20, 20).extrude(10))
        housing = housing.cut(pocket)

        return [
            (brg.solid.translate((0, 0, 10)), "F623 Bearing", "silver"),
            (housing,                          "Housing",      "gray"),
        ]
