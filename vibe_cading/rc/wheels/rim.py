# SPDX-License-Identifier: Apache-2.0

"""Parametric monolithic RC wheel rim (tire barrel + pluggable WheelFace).

Coordinate system
-----------------
* Rotation axis: ``Z`` (centred at ``X = 0, Y = 0``).
* ``Z = 0``: Rim–Hub mating plane (bottom of the monolithic structural web).
* ``+Z``: outboard / show-face side (front bead flange at ``Z = +front_projection``).
* ``-Z``: inboard / axle side (rear bead flange at ``Z = front_projection - width``).

The rim fuses a 2-step glue-bead outer barrel shell with any pluggable
:class:`~vibe_cading.rc.wheels.faces.protocol.WheelFace` style into a single
printable monolithic solid carrying a rear
:class:`~vibe_cading.rc.wheels.hub_interfaces.HubInterface` torque interlock
pocket and optional radial barrel vent holes. Ideal for bashers; for a 3-piece
modular scale wheel (separate load-bearing core + swappable faceplate), see
:class:`~vibe_cading.rc.wheels.core.WheelCore`.
"""

from __future__ import annotations

from typing import Any, Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.rc.wheels._barrel_shell import (
    WEB_SHELL_OVERLAP,
    build_barrel_shell,
    build_rear_gusset,
    cut_radial_vents,
)
from vibe_cading.rc.wheels.faces import WheelFace, resolve_wheel_face
from vibe_cading.rc.wheels.hub_interfaces import (
    HubInterface,
    resolve_hub_interface,
)
from vibe_cading.rc.wheels.specs import (
    WheelSpec,
    resolve_wheel_spec,
    validate_spec_with_hub,
)

_API_RELATIONS = {
    "WheelRim": {
        "related_classes": ["WheelCore"],
        "mating_plane": "Z=0 Rim-Hub mating plane (+Z outboard face, -Z inboard hub)",
    },
}


class WheelRim:
    """Monolithic 1-piece printable RC wheel rim (barrel + pluggable face).

    Origin ``(0, 0, 0)`` lies on the wheel rotation axis at the Rim–Hub
    mating plane. Fuses a tire-holding outer barrel (2-step glue beads) with
    a :class:`WheelFace` structural web and a rear :class:`HubInterface`
    interlock pocket. Recommended for basher durability.

    Parameters
    ----------
    preset : str
        Named category preset from :data:`WHEEL_PRESETS` (default ``"2.2_mt"``).
    hub_interface : str | HubInterface
        Hub mounting standard (``"basher_6bolt"``, ``"basher_5bolt"``,
        ``"slw"``, or a custom :class:`HubInterface` instance).
    face : str | WheelFace
        Wheel face registry name (``"monster_beetle"``) or pre-built
        :class:`WheelFace` instance defining the rim styling.
    vented : bool
        Cut radial air-vent holes through the barrel drum (default ``False``).
        Pass ``True`` to build a vented barrel when not venting tires instead.
    spec : WheelSpec | None
        Optional explicit :class:`WheelSpec` (mutually exclusive with a
        non-default ``preset``).
    profile : ProfileSpec
        Tolerance profile name or instance (defaults to global ``PRINT_PROFILE``
        / ``fdm_standard``).
    **spec_overrides
        Optional individual :class:`WheelSpec` field overrides (e.g.
        ``outer_bead_diameter=56.0, width=50.0`` for caliper-measured tires).
    """

    def __init__(
        self,
        preset: Literal[
            "2.2_mt",
            "2.2_buggy_rear",
            "2.2_crawler",
            "1.9_crawler",
            "2.8_mt",
            "2.2_3.0_sct",
        ] = "2.2_mt",
        hub_interface: str | HubInterface = "basher_6bolt",
        face: str | WheelFace = "monster_beetle",
        vented: bool = False,
        spec: WheelSpec | None = None,
        profile: ProfileSpec = None,
        **spec_overrides: Any,
    ) -> None:
        self._spec = resolve_wheel_spec(
            preset=preset, spec=spec, overrides=spec_overrides
        )
        if not vented and "vent_holes" in spec_overrides and self._spec.vent_holes > 0:
            raise ValueError(
                "Barrel venting defaults to vented=False; pass vented=True to "
                f"use vent_holes={self._spec.vent_holes} (or omit vent_holes)."
            )
        self._hub = resolve_hub_interface(hub_interface)
        validate_spec_with_hub(self._spec, self._hub)
        self._prof = resolve_profile(profile)
        self._face = resolve_wheel_face(
            face=face,
            spec=self._spec,
            hub_interface=self._hub,
            profile=self._prof,
        )
        self.vented = bool(vented and self._spec.vent_holes > 0)
        self._solid = self._build()

    @property
    def spec(self) -> WheelSpec:
        """Resolved :class:`WheelSpec` governing rim dimensions."""
        return self._spec

    @property
    def hub_interface(self) -> HubInterface:
        """Resolved :class:`HubInterface` mounted on the rim rear."""
        return self._hub

    @property
    def face(self) -> WheelFace:
        """Resolved :class:`WheelFace` fused monolithically into the rim."""
        return self._face

    def _build(self) -> Solid:
        require_build123d("WheelRim")
        gusset = build_rear_gusset(self._spec, self._hub, max_radial_leg=None)
        web = self._face.build_web_solid(
            outer_overlap=WEB_SHELL_OVERLAP, rear_gusset=gusset
        )
        solid = build_barrel_shell(self._spec).union(web)

        # Rear HubInterface mating pocket (N-lobe torque clutch or SLW pilot)
        solid = solid.cut(
            self._hub.build_barrel_pocket_cutter(profile=self._prof)
        )

        # Optional radial air vent holes through center drum (bounded inboard
        # so extreme custom positive-dish specs never drill the central hub boss)
        if self.vented:
            solid = cut_radial_vents(solid, self._spec)

        assert solid.solid_count == 1, (
            f"WheelRim: expected single contiguous solid, got "
            f"{solid.solid_count} pieces"
        )
        return solid

    @property
    def solid(self) -> Solid:
        """The single-solid monolithic rim. ``Z = 0`` is the Rim–Hub mating plane."""
        return self._solid
