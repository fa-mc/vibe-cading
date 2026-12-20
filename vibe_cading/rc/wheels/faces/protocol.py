# SPDX-License-Identifier: Apache-2.0

"""Protocol contracts for monolithic basher wheel faces and modular scale faceplates."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from vibe_cading.geometry.solid import Solid
    from vibe_cading.rc.wheels.hub_interfaces import HubInterface
    from vibe_cading.rc.wheels.specs import WheelSpec


@runtime_checkable
class WheelFace(Protocol):
    """Contract implemented by monolithic basher wheel face styles.

    Coordinate contract
    -------------------
    * Rotation axis: ``Z`` (centred at ``X = 0, Y = 0``).
    * ``Z = 0``: Rim–Hub mating plane.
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


@runtime_checkable
class WheelFaceplate(Protocol):
    """Contract implemented by every swappable decorative modular wheel faceplate.

    Coordinate contract
    -------------------
    * Rotation axis: ``Z`` (centred at ``X = 0, Y = 0``).
    * ``Z = 0``: Flat back mating plane (native FDM print bed; seats flat onto
      :class:`~vibe_cading.rc.wheels.core.WheelCore` at ``Z = +spec.web_thickness``).
    * ``+Z``: Outboard show face rising to ``faceplate_thickness`` (plus optional
      closed center hubcap dome when ``center_hole=False``).
    """

    @property
    def solid(self) -> Solid:
        """Standalone single-solid geometry of the faceplate."""
        ...

    @property
    def spec(self) -> WheelSpec:
        """The :class:`WheelSpec` this faceplate was generated for."""
        ...

    @property
    def hub_interface(self) -> HubInterface:
        """The :class:`HubInterface` bolt pattern cut into this faceplate."""
        ...

    @property
    def faceplate_thickness(self) -> float:
        """Nominal flat plate thickness in mm."""
        ...

    @property
    def center_hole(self) -> bool:
        """Whether the center wrench-access bore is open (``True``) or closed (``False``)."""
        ...
