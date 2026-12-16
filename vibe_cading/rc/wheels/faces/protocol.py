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

"""Protocol contract for interchangeable RC wheel faces."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from vibe_cading.geometry.solid import Solid
    from vibe_cading.rc.wheels.hub_interfaces import HubInterface
    from vibe_cading.rc.wheels.specs import WheelSpec


@runtime_checkable
class WheelFace(Protocol):
    """Contract implemented by every interchangeable wheel face style.

    Coordinate contract
    -------------------
    * Rotation axis: ``Z`` (centred at ``X = 0, Y = 0``).
    * ``Z = 0``: Barrel–Hub mating plane.
    * The structural face web spans ``Z ∈ [0, spec.web_thickness]`` plus optional
      raised show-face features (``Z > spec.web_thickness``) and fuses
      monolithically into :class:`~vibe_cading.rc.wheels.rim.WheelRim`.
    """

    @property
    def solid(self) -> Solid:
        """Standalone single-solid geometry of the face."""
        ...

    @property
    def spec(self) -> WheelSpec:
        """The :class:`WheelSpec` this face was generated for."""
        ...

    @property
    def hub_interface(self) -> HubInterface:
        """The :class:`HubInterface` bolt pattern cut into this face."""
        ...

    def build_web_solid(
        self,
        outer_overlap: float = 0.6,
        rear_gusset: Solid | None = None,
    ) -> Solid:
        """Build the structural face web ready to union into the rim barrel."""
        ...
