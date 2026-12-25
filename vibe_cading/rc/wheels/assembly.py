# SPDX-License-Identifier: Apache-2.0

"""2-piece basher RC wheel assembly and preview composite.

Coordinate system
-----------------
* Rotation axis: ``Z`` (centred at ``X = 0, Y = 0``).
* ``Z = 0``: Rim–Hub mating plane.
* ``+Z``: outboard show face; ``-Z``: inboard axle/knuckle side.

Note on multi-body composition
------------------------------
:class:`RcWheel` composes the monolithic printable 1-piece :class:`WheelRim`
(tire barrel + pluggable :class:`WheelFace`) and the replaceable :class:`WheelHub`
into a **2-body compound :class:`~vibe_cading.geometry.Solid`** (never ``.union()``)
for live previews, visual contracts, and exploded inspection. Ideal for basher
durability; for a 3-piece modular scale wheel (load-bearing core + swappable
decorative faceplate + hub), see
:class:`~vibe_cading.rc.wheels.modular_assembly.ModularRcWheel`.
"""

from __future__ import annotations

from typing import Any, Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.print_settings import ProfileSpec
from vibe_cading.protocols import AssemblyPiece
from vibe_cading.rc.wheels.faces import WheelFace
from vibe_cading.rc.wheels.hub import WheelHub
from vibe_cading.rc.wheels.hub_interfaces import HubInterface, resolve_hub_interface
from vibe_cading.rc.wheels.rim import WheelRim
from vibe_cading.rc.wheels.specs import WheelSpec, resolve_wheel_spec

_API_RELATIONS = {
    "RcWheel": {
        "related_classes": ["ModularRcWheel"],
        "mating_plane": "Z=0 Rim-Hub mating plane (+Z outboard face, -Z inboard hub)",
    },
}


class RcWheel:
    """2-piece parametric basher RC wheel preview/contract composite (2-body compound).

    Origin ``(0, 0, 0)`` lies on the rotation axis at the Rim–Hub mating
    plane. Use ``.rim`` and ``.hub`` for individual single-solid STL/STEP
    exports; ``.solid`` returns a 2-body compound for previewing and visual
    contracts.

    Parameters
    ----------
    preset : str
        Category preset (default ``"2.2_mt"``).
    hub_interface : str | HubInterface
        Hub mounting standard (``"basher_6bolt"``, ``"basher_5bolt"``,
        ``"slw"``, or custom :class:`HubInterface`).
    face : str | WheelFace
        Wheel face registry name (``"monster_beetle"``) or pre-built
        :class:`WheelFace` instance defining the rim face style.
    hex_across_flats : float
        Axle hex flat-to-flat size in mm (default ``14.0``).
    wheel_offset : float
        Track offset in mm relative to rim mid-plane (default ``0.0``).
    hub_height : float | None
        Direct inboard hub height (length) in mm below ``Z = 0`` (default
        ``None``, deriving ``-z_mid() + wheel_offset``). Mutually exclusive
        with a non-zero ``wheel_offset``.
    vented : bool
        Cut radial air-vent holes through the rim drum (default ``False``).
        Pass ``True`` to enable rim vent holes when not venting tires instead.
    exploded : float
        Axial explosion separation in mm applied to Hub (``-exploded``) for
        assembly inspection (default ``0.0``).
    spec : WheelSpec | None
        Optional explicit :class:`WheelSpec`.
    profile : ProfileSpec
        Tolerance profile name or instance.
    **spec_overrides
        Optional individual :class:`WheelSpec` field overrides.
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
        hex_across_flats: float = 14.0,
        wheel_offset: float = 0.0,
        hub_height: float | None = None,
        vented: bool = False,
        exploded: float = 0.0,
        spec: WheelSpec | None = None,
        profile: ProfileSpec = None,
        **spec_overrides: Any,
    ) -> None:
        if exploded < 0.0:
            raise ValueError("exploded separation must be >= 0.0")
        self._spec = resolve_wheel_spec(
            preset=preset, spec=spec, overrides=spec_overrides
        )
        if not vented and "vent_holes" in spec_overrides and self._spec.vent_holes > 0:
            raise ValueError(
                "Barrel venting defaults to vented=False; pass vented=True to "
                f"use vent_holes={self._spec.vent_holes} (or omit vent_holes)."
            )
        self._hub_interface = resolve_hub_interface(hub_interface)
        self.exploded = float(exploded)

        self.rim = WheelRim(
            spec=self._spec,
            hub_interface=self._hub_interface,
            face=face,
            vented=vented,
            profile=profile,
        )
        self.face = self.rim.face
        self.hub = WheelHub(
            hex_across_flats=hex_across_flats,
            wheel_offset=wheel_offset,
            hub_height=hub_height,
            hub_interface=self._hub_interface,
            spec=self._spec,
            profile=profile,
        )
        self._solid = self._build_compound()

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of monolithic Rim and positioned Hub."""
        asm = Assembly(name="RcWheel")
        asm.add(
            self.rim.solid,
            name="WheelRim",
            color="gold",
            explosion_vector=(0.0, 0.0, 0.0),
            material_role="structural",
        )
        hub_z = -self.exploded
        asm.add(
            self.hub.solid,
            name="WheelHub",
            loc=(0.0, 0.0, hub_z) if hub_z != 0.0 else None,
            color="royalblue",
            explosion_vector=(0.0, 0.0, -1.0),
            material_role="structural",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return colour-coded ``(solid, name, color)`` tuples for assembly preview and export."""
        return self.to_assembly().assembly_pieces()

    def _build_compound(self) -> Solid:
        require_build123d("RcWheel")
        return self.to_assembly().solid

    @property
    def solid(self) -> Solid:
        """2-body compound of monolithic Rim and positioned Hub."""
        return self._solid


def assemble(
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
    hex_across_flats: float = 14.0,
    wheel_offset: float = 0.0,
    hub_height: float | None = None,
    vented: bool = False,
    exploded: float = 0.0,
    spec: WheelSpec | None = None,
    profile: ProfileSpec = None,
    **spec_overrides: Any,
) -> list[AssemblyPiece]:
    """Build colour-coded ``(solid, name, color)`` tuples for ``--assembly`` previews."""
    return RcWheel(
        preset=preset,
        hub_interface=hub_interface,
        face=face,
        hex_across_flats=hex_across_flats,
        wheel_offset=wheel_offset,
        hub_height=hub_height,
        vented=vented,
        exploded=exploded,
        spec=spec,
        profile=profile,
        **spec_overrides,
    ).assembly_pieces()
