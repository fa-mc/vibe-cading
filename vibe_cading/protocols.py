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

"""Canonical backend-neutral structural-typing protocols for vibe-cading.

Every geometry-producing contract in the library is defined here using the
backend-neutral :class:`~vibe_cading.geometry.Solid` boundary type and
:data:`~vibe_cading.print_settings.ProfileSpec` tolerance specification.
Imports zero CAD kernels (no ``cadquery``, ``build123d``, or ``OCP``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from vibe_cading.geometry.solid import Solid
    from vibe_cading.print_settings import ProfileSpec

ColorSpec = str | tuple[float, float, float]
AssemblyPiece = tuple["Solid", str, ColorSpec]


@runtime_checkable
class PartProtocol(Protocol):
    """Structural-typing contract for any positive-geometry generator."""

    @property
    def solid(self) -> Solid:
        """Return the positive physical geometry for this part."""
        ...


@runtime_checkable
class CutterProtocol(Protocol):
    """Structural-typing contract for any boolean-cutter producer."""

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Return a boolean-subtraction solid sized for this feature."""
        ...


@runtime_checkable
class ScrewProtocol(PartProtocol, CutterProtocol, Protocol):
    """Structural-typing contract for any parametric screw generator."""

    @property
    def solid(self) -> Solid:
        """Return the positive physical model of the screw."""
        ...

    def to_cutter(
        self,
        profile: ProfileSpec = None,
        fit: str = "clearance",
    ) -> Solid:
        """Return a boolean-subtraction tool sized for this screw."""
        ...


@runtime_checkable
class NutProtocol(PartProtocol, CutterProtocol, Protocol):
    """Structural-typing contract for any parametric nut generator."""

    @property
    def solid(self) -> Solid:
        """Return the positive physical model of the nut."""
        ...

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Return a static pocket cutter for press-fitting or capturing the nut."""
        ...


@runtime_checkable
class JointProtocol(CutterProtocol, Protocol):
    """Structural-typing contract for any parametric printed-in-place joint."""

    def male(self, overlap: float = 1.0) -> Solid:
        """Return the positive joint half (pin / hook / peg)."""
        ...

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Return the negative joint cavity for boolean subtraction."""
        ...


@runtime_checkable
class FastenerDriveProtocol(CutterProtocol, Protocol):
    """Structural-typing contract for pure-cutter fastener drive recesses."""

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Return a drive recess cutter starting above Z=0 and extending in -Z."""
        ...


FastenerDrive = FastenerDriveProtocol

__all__ = [
    "AssemblyPiece",
    "ColorSpec",
    "CutterProtocol",
    "FastenerDrive",
    "FastenerDriveProtocol",
    "JointProtocol",
    "NutProtocol",
    "PartProtocol",
    "ScrewProtocol",
]
