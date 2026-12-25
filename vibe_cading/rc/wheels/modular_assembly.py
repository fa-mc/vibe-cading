# SPDX-License-Identifier: Apache-2.0

"""3-piece modular scale RC wheel assembly and preview composite.

Coordinate system
-----------------
* Rotation axis: ``Z`` (centred at ``X = 0, Y = 0``).
* ``Z = 0``: Core–Hub mating plane.
* ``+Z``: outboard show face (Faceplate seats flat on Core at ``Z = +spec.web_thickness``).
* ``-Z``: inboard axle/knuckle side.

Note on multi-body composition
------------------------------
:class:`ModularRcWheel` composes the load-bearing :class:`WheelCore`, the
swappable decorative :class:`WheelFaceplate` (optional; pass ``faceplate=None``
for a bare structural core + hub), and the replaceable :class:`WheelHub` into a
**3-body compound :class:`~vibe_cading.geometry.Solid`** (never ``.union()``)
for live previews and exploded inspection. Each part prints and exports
independently via :class:`WheelCore`, :class:`MeshFaceplate` /
:class:`MonsterBeetleFaceplate`, and :class:`WheelHub`. For bashers, see the
monolithic 2-piece :class:`~vibe_cading.rc.wheels.assembly.RcWheel`.
"""

from __future__ import annotations

from typing import Any, Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.print_settings import ProfileSpec
from vibe_cading.protocols import AssemblyPiece
from vibe_cading.rc.wheels.core import WheelCore
from vibe_cading.rc.wheels.faces import WheelFaceplate, resolve_wheel_faceplate
from vibe_cading.rc.wheels.hub import WheelHub
from vibe_cading.rc.wheels.hub_interfaces import HubInterface, resolve_hub_interface
from vibe_cading.rc.wheels.specs import WheelSpec, resolve_wheel_spec

_API_RELATIONS = {
    "ModularRcWheel": {
        "assembly_members": [
            "WheelCore",
            "WheelHub",
            "MeshFaceplate",
            "MonsterBeetleFaceplate",
        ],
        "related_classes": ["RcWheel"],
        "mating_plane": (
            "Z=0 Core-Hub mating plane; Z=+spec.web_thickness Core-Faceplate seat "
            "(+Z outboard, -Z inboard)"
        ),
    },
}


class ModularRcWheel:
    """3-piece modular scale RC wheel preview composite (3-body compound).

    Origin ``(0, 0, 0)`` lies on the rotation axis at the Core–Hub mating
    plane. Use ``.core``, ``.faceplate``, and ``.hub`` for individual
    single-solid STL/STEP exports; ``.solid`` returns a 3-body compound
    (2-body when ``faceplate=None``) for previewing and inspection.

    Parameters
    ----------
    preset : str
        Category preset (default ``"2.2_mt"``).
    hub_interface : str | HubInterface
        Hub mounting standard (``"basher_6bolt"``, ``"basher_5bolt"``,
        ``"slw"``, or custom :class:`HubInterface`).
    faceplate : str | WheelFaceplate | None
        Swappable decorative faceplate registry name (``"mesh"`` default,
        ``"monster_beetle"``), pre-built :class:`WheelFaceplate` instance,
        or ``None`` for a bare Core + Hub wheel.
    web_style : str
        Core structural web layout: ``"spoked"`` (default) or ``"solid"``.
    center_hole : bool | None
        Faceplate center wrench-access bore toggle. ``None`` (default) opens
        the bore for string registry names and inherits ``faceplate.center_hole``
        for pre-built instances; passing an explicit conflicting boolean raises
        ``ValueError``. The Core and Hub always preserve open hex/nut access.
    hex_across_flats : float
        Axle hex flat-to-flat size in mm (default ``14.0``).
    wheel_offset : float
        Track offset in mm relative to barrel mid-plane (default ``0.0``).
    hub_height : float | None
        Direct inboard hub height (length) in mm below ``Z = 0`` (default
        ``None``, deriving ``-z_mid() + wheel_offset``). Mutually exclusive
        with a non-zero ``wheel_offset``.
    vented : bool
        Cut radial air-vent holes through the core drum (default ``False``).
    exploded : float
        Axial explosion separation in mm applied symmetrically to Faceplate
        (``+exploded``) and Hub (``-exploded``) for inspection (default ``0.0``).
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
        faceplate: str | WheelFaceplate | None = "mesh",
        web_style: Literal["spoked", "solid"] = "spoked",
        center_hole: bool | None = None,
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
        if faceplate is None and center_hole is not None:
            raise ValueError(
                "center_hole applies to the decorative faceplate and cannot be "
                "set when faceplate=None."
            )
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

        self.core = WheelCore(
            spec=self._spec,
            hub_interface=self._hub_interface,
            web_style=web_style,
            vented=vented,
            profile=profile,
        )
        self.faceplate: WheelFaceplate | None = (
            None
            if faceplate is None
            else resolve_wheel_faceplate(
                faceplate=faceplate,
                spec=self._spec,
                hub_interface=self._hub_interface,
                center_hole=center_hole,
                profile=profile,
            )
        )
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
        """Return a backend-neutral :class:`Assembly` ordered inboard (-Z) -> outboard (+Z)."""
        asm = Assembly(name="ModularRcWheel")
        hub_z = -self.exploded
        asm.add(
            self.hub.solid,
            name="WheelHub",
            loc=(0.0, 0.0, hub_z) if hub_z != 0.0 else None,
            color="darkorange",
            explosion_vector=(0.0, 0.0, -1.0),
            material_role="structural",
        )
        asm.add(
            self.core.solid,
            name="WheelCore",
            color="dimgray",
            explosion_vector=(0.0, 0.0, 0.0),
            material_role="structural",
        )
        if self.faceplate is not None:
            face_z = self._spec.web_thickness + self.exploded
            asm.add(
                self.faceplate.solid,
                name="WheelFaceplate",
                loc=(0.0, 0.0, face_z) if face_z != 0.0 else None,
                color="royalblue",
                explosion_vector=(0.0, 0.0, 1.0),
                material_role="cosmetic",
            )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return colour-coded ``(solid, name, color)`` tuples ordered inboard -> outboard."""
        return self.to_assembly().assembly_pieces()

    def _build_compound(self) -> Solid:
        require_build123d("ModularRcWheel")
        return self.to_assembly().solid

    @property
    def solid(self) -> Solid:
        """Multi-body compound of Core, optional positioned Faceplate, and Hub."""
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
    faceplate: str | WheelFaceplate | None = "mesh",
    web_style: Literal["spoked", "solid"] = "spoked",
    center_hole: bool | None = None,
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
    return ModularRcWheel(
        preset=preset,
        hub_interface=hub_interface,
        faceplate=faceplate,
        web_style=web_style,
        center_hole=center_hole,
        hex_across_flats=hex_across_flats,
        wheel_offset=wheel_offset,
        hub_height=hub_height,
        vented=vented,
        exploded=exploded,
        spec=spec,
        profile=profile,
        **spec_overrides,
    ).assembly_pieces()
