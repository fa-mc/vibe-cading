# SPDX-License-Identifier: Apache-2.0

"""Motorsport split Y-spoke mesh decorative RC wheel faceplate.

Coordinate system
-----------------
* Rotation axis: ``Z`` (centred at ``X = 0, Y = 0``).
* ``Z = 0``: Flat back mating face (native FDM print bed; seats flat onto
  :class:`~vibe_cading.rc.wheels.core.WheelCore` at ``Z = +spec.web_thickness``).
* ``+Z``: Outboard show face rising to ``faceplate_thickness`` (plus optional
  45°-vaulted closed center hubcap dome when ``center_hole=False``).

Design features
---------------
* Clean, unbroken circular outer perimeter ring (radially located inside the
  Core's inner barrel wall) with a 45° outer cosmetic lip bevel.
* ``spoke_groups`` pairs of split Y-spokes (auto-matching
  ``hub_interface.bolt_count``: 6 Y-forks = 12 branches on 6-lug, 5 Y-forks =
  10 branches on 5-lug) with rounded root blends and print-safe ``>= 3*e``
  spoke width.
* ``N`` front-entry bolt bores locking the faceplate cleanly to Core and Hub.
* User-toggleable ``center_hole`` (``True`` default for direct M4 locknut
  wrench access; ``False`` for a support-free closed scale center hubcap).
"""

from __future__ import annotations

import math
from typing import Any, Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece
from vibe_cading.rc.wheels.faces._common import (
    apply_center_feature,
    cut_faceplate_bolts,
    validate_faceplate_thickness,
)
from vibe_cading.rc.wheels.hub_interfaces import (
    HubInterface,
    resolve_hub_interface,
)
from vibe_cading.rc.wheels.specs import (
    DEFAULT_FACEPLATE_THICKNESS,
    WheelSpec,
    resolve_wheel_spec,
    validate_spec_with_hub,
)

# Minimum printable spoke width (3 * 0.45 mm extrusion width)
_MIN_SPOKE_WIDTH: float = 1.35
_OUTER_RING_WIDTH: float = 2.20
_OUTER_LIP_CHAMFER: float = 0.60
_HUB_RING_HEAD_MARGIN: float = 0.60
# Counterbored lug bolts cut out to head_dia/2 -> require >= 3*e (1.35 mm) outer rim wall
_HUB_RING_RECESSED_HEAD_MARGIN: float = 1.40

_API_RELATIONS = {
    "MeshFaceplate": {
        "mating_plane": "Z=0 flat back face seating on WheelCore at Z=+spec.web_thickness",
    },
}


def _build_spoke_capsule(
    bd,
    p0: tuple[float, float],
    p1: tuple[float, float],
    width: float,
    height: float,
) -> Solid:
    """Build a vertical stadium/capsule bar from ``p0`` to ``p1`` spanning ``Z ∈ [0, height]``."""
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    length = math.hypot(dx, dy)
    ang_deg = math.degrees(math.atan2(dy, dx))
    mx = 0.5 * (p0[0] + p1[0])
    my = 0.5 * (p0[1] + p1[1])
    # SlotOverall total length = length + width (round end caps centered at p0 and p1)
    return Solid.from_native(
        bd.Pos(mx, my, 0.0)
        * bd.Rot(0.0, 0.0, ang_deg)
        * bd.extrude(bd.SlotOverall(length + width, width).face(), amount=height, dir=(0.0, 0.0, 1.0))
    )


class MeshFaceplate:
    """Swappable split Y-spoke mesh decorative RC wheel faceplate.

    Origin ``(0, 0, 0)`` lies on the rotation axis at the flat back mating
    plane (native FDM print bed). Automatically matches 6-lug (12-branch) or
    5-lug (10-branch) symmetry from ``hub_interface``.

    Parameters
    ----------
    preset : str
        Named category preset from :data:`WHEEL_PRESETS` (default ``"2.2_mt"``).
    hub_interface : str | HubInterface
        Hub mounting standard (``"basher_6bolt"``, ``"basher_5bolt"``,
        ``"slw"``, or custom :class:`HubInterface`).
    center_hole : bool
        Keep the center wrench bore open for direct M4 locknut access
        (default ``True``); pass ``False`` for a closed scale center hubcap
        clearing the M4 locknut and stub axle.
    faceplate_thickness : float
        Nominal flat faceplate thickness in mm (default ``3.2``).
    spoke_groups : int | None
        Number of split Y-spoke groups (``None`` defaults to
        ``hub_interface.bolt_count``: 6 on 6-lug, 5 on 5-lug; min ``3``).
    spoke_width : float
        Width of each Y-spoke branch in mm (default ``2.0``, min ``1.35``).
    recess_bolts : bool
        If ``True``, counterbore front lug bolts (requires thicker
        ``faceplate_thickness``); default ``False`` uses proud scale heads.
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
        center_hole: bool = True,
        faceplate_thickness: float = DEFAULT_FACEPLATE_THICKNESS,
        spoke_groups: int | None = None,
        spoke_width: float = 2.0,
        recess_bolts: bool = False,
        spec: WheelSpec | None = None,
        profile: ProfileSpec = None,
        **spec_overrides: Any,
    ) -> None:
        self._spec = resolve_wheel_spec(
            preset=preset, spec=spec, overrides=spec_overrides
        )
        self._hub = resolve_hub_interface(hub_interface)
        validate_spec_with_hub(self._spec, self._hub)
        self._prof = resolve_profile(profile)
        self._faceplate_thickness = float(faceplate_thickness)
        self._center_hole = bool(center_hole)
        self.recess_bolts = bool(recess_bolts)

        validate_faceplate_thickness(
            spec=self._spec,
            hub_interface=self._hub,
            faceplate_thickness=self._faceplate_thickness,
            recess_bolts=self.recess_bolts,
            tol=self._prof,
        )

        resolved_groups = (
            self._hub.bolt_count if spoke_groups is None else int(spoke_groups)
        )
        if resolved_groups < 3:
            raise ValueError("spoke_groups must be >= 3")
        if spoke_width < _MIN_SPOKE_WIDTH:
            raise ValueError(
                f"spoke_width ({spoke_width:.2f} mm) must be >= {_MIN_SPOKE_WIDTH:.2f} mm "
                f"(3 extrusion widths for FDM printability)"
            )
        self.spoke_groups = resolved_groups
        self.spoke_width = float(spoke_width)

        self._solid = self._build()
        assert self._solid.solid_count == 1, (
            f"MeshFaceplate: expected single contiguous solid, got "
            f"{self._solid.solid_count} pieces"
        )

    @property
    def spec(self) -> WheelSpec:
        """Resolved :class:`WheelSpec` governing faceplate envelope."""
        return self._spec

    @property
    def hub_interface(self) -> HubInterface:
        """Resolved :class:`HubInterface` for the bolt pattern."""
        return self._hub

    @property
    def faceplate_thickness(self) -> float:
        """Nominal flat faceplate thickness in mm."""
        return self._faceplate_thickness

    @property
    def center_hole(self) -> bool:
        """Whether the center wrench-access bore is open (``True``) or closed (``False``)."""
        return self._center_hole

    def _build(self) -> Solid:
        bd = require_build123d("MeshFaceplate")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        s = self._spec
        tol = self._prof
        t = self._faceplate_thickness

        r_outer = s.outer_inner_radius() - tol.free.radial
        r_ring_in = r_outer - _OUTER_RING_WIDTH

        r_bolt = self._hub.bolt_circle_diameter / 2.0
        head_dia, _ = self._hub.bolt_head_dims(tol)
        head_margin = (
            _HUB_RING_RECESSED_HEAD_MARGIN
            if self.recess_bolts
            else _HUB_RING_HEAD_MARGIN
        )
        r_hub_ring = r_bolt + head_dia / 2.0 + head_margin
        if r_ring_in <= r_hub_ring + 0.5:
            raise ValueError(
                f"MeshFaceplate outer ring inner radius ({r_ring_in:.2f} mm) leaves "
                f"insufficient spoke span outside hub ring ({r_hub_ring:.2f} mm)."
            )

        # 1. Clean circular outer perimeter ring with a 45-deg top cosmetic bevel
        chamfer = min(_OUTER_LIP_CHAMFER, max(0.0, t - 1.0))
        env_pts = [
            (0.0, 0.0),
            (r_outer, 0.0),
            (r_outer, t - chamfer),
            (r_outer - chamfer, t),
            (0.0, t),
        ]
        env_wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in env_pts], close=True)
        beveled_envelope = Solid.from_native(
            bd.revolve(bd.Face(env_wire), axis=bd.Axis.Z, revolution_arc=360.0)
        )
        outer_ring = Solid.from_native(
            bd.Cylinder(radius=r_outer, height=t, align=align_min)
        ).cut(
            Solid.from_native(
                bd.Pos(0.0, 0.0, -1.0)
                * bd.Cylinder(radius=r_ring_in, height=t + 2.0, align=align_min)
            )
        )
        part = outer_ring.intersect(beveled_envelope)

        # 2. Solid central bolt hub ring (full thickness for bolt clamping bearing)
        hub_ring = Solid.from_native(
            bd.Cylinder(radius=r_hub_ring, height=t, align=align_min)
        )
        part = part.union(hub_ring)

        # 3. Split Y-spoke branches radiating from the bolt axes to the outer ring
        pitch_deg = 360.0 / self.spoke_groups
        inner_half_deg = min(7.0, 0.20 * pitch_deg)
        outer_half_deg = min(17.0, 0.28 * pitch_deg)
        r_start = max(r_bolt, r_hub_ring - 1.2)
        r_end = min(r_outer - chamfer - 0.3, r_ring_in + 1.0)

        for i in range(self.spoke_groups):
            base_deg = self._hub.bolt_angle_offset_deg + i * pitch_deg
            for sign in (-1.0, 1.0):
                a0 = math.radians(base_deg + sign * inner_half_deg)
                a1 = math.radians(base_deg + sign * outer_half_deg)
                p0 = (r_start * math.cos(a0), r_start * math.sin(a0))
                p1 = (r_end * math.cos(a1), r_end * math.sin(a1))
                spoke = _build_spoke_capsule(bd, p0, p1, self.spoke_width, t)
                part = part.union(spoke)

        # Clip whole plate to beveled outer envelope in case spoke tips near compact rims
        part = part.intersect(beveled_envelope)

        # 4. Open center wrench bore (center_hole=True) or closed 45-deg vaulted dome
        part = apply_center_feature(
            part=part,
            spec=s,
            hub_interface=self._hub,
            faceplate_thickness=t,
            center_hole=self._center_hole,
            recess_bolts=self.recess_bolts,
            tol=tol,
        )

        # 5. Front-entry N-bolt clearance or counterbored holes
        return cut_faceplate_bolts(
            part=part,
            hub_interface=self._hub,
            faceplate_thickness=t,
            recess_bolts=self.recess_bolts,
            tol=tol,
        )

    @property
    def solid(self) -> Solid:
        """Standalone single-solid faceplate geometry (``Z = 0`` flat print bed)."""
        return self._solid

    @classmethod
    def demo(cls, **kwargs: Any) -> list[AssemblyPiece]:
        """Side-by-side comparison of 6-lug open, 6-lug closed, and 5-lug open mesh plates."""
        profile = kwargs.get("profile")
        open_6 = cls(hub_interface="basher_6bolt", center_hole=True, profile=profile)
        closed_6 = cls(hub_interface="basher_6bolt", center_hole=False, profile=profile)
        open_5 = cls(hub_interface="basher_5bolt", center_hole=True, profile=profile)
        return [
            (open_6.solid.translate((-60.0, 0.0, 0.0)), "Mesh_6Lug_Open", "royalblue"),
            (closed_6.solid, "Mesh_6Lug_ClosedCap", "steelblue"),
            (open_5.solid.translate((60.0, 0.0, 0.0)), "Mesh_5Lug_Open", "deepskyblue"),
        ]
