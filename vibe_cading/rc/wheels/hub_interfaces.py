# SPDX-License-Identifier: Apache-2.0

"""Replaceable hub-to-wheel interface protocols and standard implementations.

Defines the :class:`HubInterfaceSpec` (pure-data/pure-math) and
:class:`HubInterface` (geometry-builder) runtime-checkable protocols and three
concrete mounting standards:

* :class:`Basher6BoltInterface` (``"basher_6bolt"``): Open metric 6× M3 pattern
  on a 21.0 mm bolt circle with a 2.8 mm deep 6-lobe scalloped positive torque
  clutch and a Ø 12.2 mm center wrench bore so the M4 wheel locknut seats
  directly on the replaceable hub. Carries basher drive torque without putting
  bolts in shear and fits both 12 mm and 14 mm hex drives coplanar inside the
  hub body.
* :class:`Basher5BoltInterface` (``"basher_5bolt"``): Open metric 5-lug (5× M3)
  pattern on a 22.0 mm bolt circle clocked at 18°, 90°, 162°, 234°, 306° (Y-axis
  symmetric and optimal 6° clearance from all 6 axle hex corners) with a 2.8 mm
  deep 5-lobe scalloped positive torque clutch and Ø 12.2 mm center wrench bore;
  fits both 12 mm and 14 mm hex drives coplanar.
* :class:`SlwInterface` (``"slw"``): Vanquish SLW compatible 6× 4-40 pattern on
  a 0.666" (16.92 mm) bolt circle with a 0.500" (12.70 mm) hub-centric pilot.

Coordinate convention
---------------------
``Z = 0`` is the Core–Hub mating shoulder plane.
* :meth:`HubInterface.build_hub_body` spans ``Z ∈ [-thickness, 0]``.
* :meth:`HubInterface.build_hub_interlock` spans ``Z ∈ [-overlap, +interlock_depth]``.
* :meth:`HubInterface.build_barrel_pocket_cutter` cuts into ``+Z`` from ``Z = 0``
  with an outward entry overcut in ``-Z``.

Backend isolation
-----------------
Importing this module loads zero CAD kernels (no ``cadquery``, ``build123d``,
or ``OCP``). Concrete geometry builders lazily import ``build123d`` inside their
method bodies and return backend-neutral :class:`~vibe_cading.geometry.Solid`.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from vibe_cading.mechanical.screws.constants import IMPERIAL_SIZES, METRIC_SIZES
from vibe_cading.print_settings import ProfileSpec, resolve_profile

if TYPE_CHECKING:
    from vibe_cading.geometry.solid import Solid

# Entry-face outward overcut (mm) so boolean cutters never sit coincident with Z=0.
_POCKET_ENTRY_OVERCUT: float = 0.5

# Minimum radial wall (mm) required between an axle hex socket and a coplanar
# bolt pilot bore before a hub must step the hex axially behind bolts.
# Vanquish SLW (16.92 mm BCD) leaves 1.04 mm on a 12 mm hex (coplanar by design)
# and 0.04 mm on a 14 mm hex (radial clash -> requires stepped hub).
_MIN_COPLANAR_HEX_WALL: float = 0.95


def _build_n_lobe_prism(
    n_lobes: int,
    z0: float,
    height: float,
    bcd: float,
    lobe_radius: float,
    valley_radius: float,
    angle_offset_deg: float,
    radial_offset: float = 0.0,
) -> Solid:
    """Build a 3D scalloped ``n_lobes``-lobe prism spanning ``[z0, z0 + height]``."""
    from vibe_cading._b123d_utils import require_build123d
    from vibe_cading.geometry.solid import Solid

    bd = require_build123d("_build_n_lobe_prism")
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

    r_bolt = bcd / 2.0
    r_val = valley_radius + radial_offset
    r_lob = lobe_radius + radial_offset
    step_deg = 360.0 / n_lobes

    solid = Solid.from_native(
        bd.Pos(0.0, 0.0, z0) * bd.Cylinder(radius=r_val, height=height, align=align_min)
    )
    for i in range(n_lobes):
        ang = math.radians(angle_offset_deg + i * step_deg)
        cx = r_bolt * math.cos(ang)
        cy = r_bolt * math.sin(ang)
        lobe = Solid.from_native(
            bd.Pos(cx, cy, z0) * bd.Cylinder(radius=r_lob, height=height, align=align_min)
        )
        solid = solid.union(lobe)
    return solid


def _min_distance_point_to_hex(px: float, py: float, hex_flat_r: float) -> float:
    """Return signed 2D distance from ``(px, py)`` to a regular hexagon.

    Matches CadQuery's ``polygon(6, ...)`` orientation (vertices at
    ``0°, 60°, ..., 300°`` and flat outward normals at ``30°, 90°, ..., 330°``).
    Positive outside the hexagon, negative inside.
    """
    # Check signed half-plane distances against the 6 flat outward normals
    max_halfplane = max(
        px * math.cos(math.radians(30.0 + i * 60.0))
        + py * math.sin(math.radians(30.0 + i * 60.0))
        - hex_flat_r
        for i in range(6)
    )
    if max_halfplane <= 0.0:
        return max_halfplane

    hex_corner_r = hex_flat_r / math.cos(math.radians(30.0))
    verts = [
        (
            hex_corner_r * math.cos(math.radians(i * 60.0)),
            hex_corner_r * math.sin(math.radians(i * 60.0)),
        )
        for i in range(6)
    ]
    min_dist = float("inf")
    for i in range(6):
        ax, ay = verts[i]
        bx, by = verts[(i + 1) % 6]
        abx, aby = bx - ax, by - ay
        ab_len_sq = abx * abx + aby * aby
        t = max(0.0, min(1.0, ((px - ax) * abx + (py - ay) * aby) / ab_len_sq))
        cx = ax + t * abx
        cy = ay + t * aby
        d = math.hypot(px - cx, py - cy)
        if d < min_dist:
            min_dist = d
    return min_dist


@runtime_checkable
class HubInterfaceSpec(Protocol):
    """Pure-data dimensional and pure-math contract for a wheel hub standard.

    Captures the 14 dimensional attributes and 5 kernel-free math helpers
    shared across backends without requiring any geometry builder methods.
    """

    name: str
    bolt_count: int
    bolt_circle_diameter: float
    bolt_angle_offset_deg: float
    interlock_depth: float
    bolt_entry_z: float
    center_bore_diameter: float
    hub_nut_well_diameter: float
    min_boss_radius: float
    default_hex_depth: float
    max_hex_roof_z: float
    nominal_bolt_clearance_diameter: float
    nominal_bolt_head_diameter: float
    nominal_bolt_head_depth: float

    def bolt_positions(self) -> list[tuple[float, float]]:
        """Return ``(x, y)`` coordinates for every bolt hole in the pattern."""
        ...

    def bolt_clearance_diameter(
        self, profile: ProfileSpec = None
    ) -> float:
        """Printed through-bolt clearance diameter (mm)."""
        ...

    def bolt_head_dims(
        self, profile: ProfileSpec = None
    ) -> tuple[float, float]:
        """Printed ``(diameter, depth)`` for the front bolt counterbore (mm)."""
        ...

    def bolt_tap_diameter(
        self, profile: ProfileSpec = None
    ) -> float:
        """Printed direct self-tapping pilot diameter in the Hub (mm)."""
        ...

    def check_hex_clearance(
        self,
        hex_across_flats: float,
        profile: ProfileSpec = None,
    ) -> tuple[bool, float]:
        """Check if ``hex_across_flats`` fits coplanar inside the bolt circle.

        Returns ``(fits_coplanar, min_wall_mm)`` where ``min_wall_mm`` is the
        thinnest radial wall between the printed hex socket and either the bolt
        pilot bores or the hub outer wall.
        """
        ...


@runtime_checkable
class HubInterface(HubInterfaceSpec, Protocol):
    """Contract between a wheel core/faceplate and a replaceable wheel hub."""

    def build_hub_body(self, thickness: float) -> Solid:
        """Outer hub envelope spanning ``Z ∈ [-thickness, 0]``."""
        ...

    def build_hub_interlock(self, overlap: float = 0.5) -> Solid:
        """Positive torque clutch / center pilot spanning ``Z ∈ [-overlap, +interlock_depth]``."""
        ...

    def build_barrel_pocket_cutter(
        self, profile: ProfileSpec = None
    ) -> Solid:
        """Subtractive cutter for the rear mating recess on the Core."""
        ...

    def build_barrel_boss_ring(
        self,
        web_thickness: float,
        profile: ProfileSpec = None,
    ) -> Solid:
        """Central structural boss ring of the Core web spanning ``Z ∈ [0, web_thickness]``."""
        ...


class _BasherLobeBase:
    """Shared M3 scalloped N-lobe torque-clutch geometry for basher hub interfaces."""

    name: str
    bolt_count: int
    bolt_circle_diameter: float
    bolt_angle_offset_deg: float
    interlock_depth: float = 2.8
    # Bolts pass through the N-lobe bosses up to Z = +interlock_depth (+2.8 mm)
    bolt_entry_z: float = 2.8
    center_bore_diameter: float = 12.2
    hub_nut_well_diameter: float = 12.2
    default_hex_depth: float = 5.5
    max_hex_roof_z: float = 1.0
    body_lobe_radius: float = 3.85
    lobe_radius: float = 3.05
    valley_radius: float
    flange_shoulder_step: float = 0.8
    barrel_boss_wall: float = 1.60
    # Nominal M3 fastener values sourced from METRIC_SIZES["M3"]
    nominal_bolt_clearance_diameter: float = float(METRIC_SIZES["M3"]["clearance"])
    nominal_bolt_head_diameter: float = float(METRIC_SIZES["M3"]["socket_head_dia"])
    nominal_bolt_head_depth: float = float(METRIC_SIZES["M3"]["socket_head_h"])
    # 2.60 mm nominal + press.radial (0.04 on fdm_standard -> 2.68 mm printed)
    # gives crisp self-tapping thread bite in PLA/PETG/TPU 72D without splitting.
    nominal_bolt_tap_diameter: float = 2.60
    min_boss_radius: float

    def bolt_positions(self) -> list[tuple[float, float]]:
        r = self.bolt_circle_diameter / 2.0
        step_deg = 360.0 / self.bolt_count
        return [
            (
                r * math.cos(math.radians(self.bolt_angle_offset_deg + i * step_deg)),
                r * math.sin(math.radians(self.bolt_angle_offset_deg + i * step_deg)),
            )
            for i in range(self.bolt_count)
        ]

    def bolt_clearance_diameter(
        self, profile: ProfileSpec = None
    ) -> float:
        tol = resolve_profile(profile)
        return self.nominal_bolt_clearance_diameter + 2.0 * tol.free.radial

    def bolt_head_dims(
        self, profile: ProfileSpec = None
    ) -> tuple[float, float]:
        tol = resolve_profile(profile)
        return (
            self.nominal_bolt_head_diameter + 2.0 * max(0.0, tol.free.radial),
            self.nominal_bolt_head_depth + tol.free.axial,
        )

    def bolt_tap_diameter(
        self, profile: ProfileSpec = None
    ) -> float:
        tol = resolve_profile(profile)
        return self.nominal_bolt_tap_diameter + 2.0 * tol.press.radial

    def build_hub_body(self, thickness: float) -> Solid:
        return _build_n_lobe_prism(
            n_lobes=self.bolt_count,
            z0=-thickness,
            height=thickness,
            bcd=self.bolt_circle_diameter,
            lobe_radius=self.body_lobe_radius,
            valley_radius=self.valley_radius + self.flange_shoulder_step,
            angle_offset_deg=self.bolt_angle_offset_deg,
            radial_offset=0.0,
        )

    def build_hub_interlock(self, overlap: float = 0.5) -> Solid:
        return _build_n_lobe_prism(
            n_lobes=self.bolt_count,
            z0=-overlap,
            height=self.interlock_depth + overlap,
            bcd=self.bolt_circle_diameter,
            lobe_radius=self.lobe_radius,
            valley_radius=self.valley_radius,
            angle_offset_deg=self.bolt_angle_offset_deg,
            radial_offset=0.0,
        )

    def build_barrel_pocket_cutter(
        self, profile: ProfileSpec = None
    ) -> Solid:
        tol = resolve_profile(profile)
        depth = self.interlock_depth + tol.slip.axial
        return _build_n_lobe_prism(
            n_lobes=self.bolt_count,
            z0=-_POCKET_ENTRY_OVERCUT,
            height=depth + _POCKET_ENTRY_OVERCUT,
            bcd=self.bolt_circle_diameter,
            lobe_radius=self.lobe_radius,
            valley_radius=self.valley_radius,
            angle_offset_deg=self.bolt_angle_offset_deg,
            radial_offset=tol.slip.radial,
        )

    def build_barrel_boss_ring(
        self,
        web_thickness: float,
        profile: ProfileSpec = None,
    ) -> Solid:
        tol = resolve_profile(profile)
        return _build_n_lobe_prism(
            n_lobes=self.bolt_count,
            z0=0.0,
            height=web_thickness,
            bcd=self.bolt_circle_diameter,
            lobe_radius=self.lobe_radius,
            valley_radius=self.valley_radius,
            angle_offset_deg=self.bolt_angle_offset_deg,
            radial_offset=self.barrel_boss_wall + tol.slip.radial,
        )

    def check_hex_clearance(
        self,
        hex_across_flats: float,
        profile: ProfileSpec = None,
    ) -> tuple[bool, float]:
        tol = resolve_profile(profile)
        hex_flat_r = hex_across_flats / 2.0 + tol.free.radial
        hex_corner_r = hex_flat_r / math.cos(math.radians(30.0))
        bolt_feature_r = self.bolt_tap_diameter(tol) / 2.0

        wall_to_bolt = min(
            _min_distance_point_to_hex(bx, by, hex_flat_r) - bolt_feature_r
            for bx, by in self.bolt_positions()
        )
        wall_to_valley = (self.valley_radius + self.flange_shoulder_step) - hex_corner_r
        min_wall = min(wall_to_bolt, wall_to_valley)
        return (min_wall >= _MIN_COPLANAR_HEX_WALL, min_wall)


class Basher6BoltInterface(_BasherLobeBase):
    """Open metric 6-bolt basher hub interface with 6-lobe torque interlock.

    Uses six ISO M3 cap screws on a 21.0 mm bolt circle clocked at 30°, 90°, ...,
    330° (opposite the flats of CadQuery's default hexagon) around an open
    Ø 12.2 mm center wrench bore so the M4 wheel locknut seats directly on the
    Hub through the core center hole. Rotational drive torque is transmitted
    through a 2.8 mm deep 6-lobe scalloped clutch pocket rather than bolt shear.
    """

    name: str = "basher_6bolt"
    bolt_count: int = 6
    bolt_circle_diameter: float = 21.0
    bolt_angle_offset_deg: float = 30.0
    valley_radius: float = 10.2
    min_boss_radius: float = 15.15  # (21.0/2) + 3.05 + 1.60


class Basher5BoltInterface(_BasherLobeBase):
    """Open metric 5-lug basher hub interface with 5-lobe torque interlock.

    Uses five ISO M3 cap screws on a 22.0 mm bolt circle clocked at 18°, 90°,
    162°, 234°, 306° (Y-axis symmetric and optimal 6° clearance from all 6
    axle hex corners) around an open Ø 12.2 mm center wrench bore. Transmits
    100% of drive torque via a 2.8 mm deep 5-lobe scalloped clutch and fits
    both 12 mm and 14 mm hexes coplanar inside the hub body.
    """

    name: str = "basher_5bolt"
    bolt_count: int = 5
    bolt_circle_diameter: float = 22.0
    bolt_angle_offset_deg: float = 18.0
    valley_radius: float = 10.4
    min_boss_radius: float = 15.65  # (22.0/2) + 3.05 + 1.60


class SlwInterface:
    """Vanquish SLW compatible 6-bolt hub interface (0.666" BCD, 0.500" pilot).

    Compatible with off-the-shelf CNC aluminium SLW hubs as well as 3D-printed
    hubs. Uses six 4-40 socket-head cap screws on a 16.92 mm bolt circle and a
    12.70 mm hub-centric pilot ring.
    """

    name: str = "slw"
    bolt_count: int = 6
    bolt_circle_diameter: float = 16.92     # 0.666 in
    bolt_angle_offset_deg: float = 30.0
    interlock_depth: float = 2.0
    # SLW bolts enter the flat hub flange at Z = 0 (the Ø 12.70 pilot stops at R = 6.35)
    bolt_entry_z: float = 0.0
    pilot_diameter: float = 12.70           # 0.500 in
    # Open center wrench bore (leaves a 0.65 mm radial shoulder over the
    # Ø 12.70 mm pilot pocket while clearing an M4 locknut / thin-wall driver
    # seated directly on the Hub).
    center_bore_diameter: float = 11.2
    hub_nut_well_diameter: float = 10.0
    flange_radius: float = 11.2
    default_hex_depth: float = 4.5
    max_hex_roof_z: float = -0.1
    barrel_boss_radius: float = 12.2
    # 4-40 screw dims from IMPERIAL_SIZES["4-40"] (major 2.845 mm)
    nominal_bolt_clearance_diameter: float = 3.10
    nominal_bolt_head_diameter: float = float(IMPERIAL_SIZES["4-40"]["socket_head_dia"])
    nominal_bolt_head_depth: float = float(IMPERIAL_SIZES["4-40"]["socket_head_h"])
    nominal_bolt_tap_diameter: float = 2.45
    min_boss_radius: float = 12.2

    def bolt_positions(self) -> list[tuple[float, float]]:
        r = self.bolt_circle_diameter / 2.0
        step_deg = 360.0 / self.bolt_count
        return [
            (
                r * math.cos(math.radians(self.bolt_angle_offset_deg + i * step_deg)),
                r * math.sin(math.radians(self.bolt_angle_offset_deg + i * step_deg)),
            )
            for i in range(self.bolt_count)
        ]

    def bolt_clearance_diameter(
        self, profile: ProfileSpec = None
    ) -> float:
        tol = resolve_profile(profile)
        return self.nominal_bolt_clearance_diameter + 2.0 * tol.free.radial

    def bolt_head_dims(
        self, profile: ProfileSpec = None
    ) -> tuple[float, float]:
        tol = resolve_profile(profile)
        return (
            self.nominal_bolt_head_diameter + 2.0 * max(0.0, tol.free.radial),
            self.nominal_bolt_head_depth + tol.free.axial,
        )

    def bolt_tap_diameter(
        self, profile: ProfileSpec = None
    ) -> float:
        tol = resolve_profile(profile)
        return self.nominal_bolt_tap_diameter + 2.0 * tol.press.radial

    def build_hub_body(self, thickness: float) -> Solid:
        from vibe_cading._b123d_utils import require_build123d
        from vibe_cading.geometry.solid import Solid

        bd = require_build123d("SlwInterface")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        return Solid.from_native(
            bd.Pos(0.0, 0.0, -thickness)
            * bd.Cylinder(radius=self.flange_radius, height=thickness, align=align_min)
        )

    def build_hub_interlock(self, overlap: float = 0.5) -> Solid:
        from vibe_cading._b123d_utils import require_build123d
        from vibe_cading.geometry.solid import Solid

        bd = require_build123d("SlwInterface")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        return Solid.from_native(
            bd.Pos(0.0, 0.0, -overlap)
            * bd.Cylinder(
                radius=self.pilot_diameter / 2.0,
                height=self.interlock_depth + overlap,
                align=align_min,
            )
        )

    def build_barrel_pocket_cutter(
        self, profile: ProfileSpec = None
    ) -> Solid:
        from vibe_cading._b123d_utils import require_build123d
        from vibe_cading.geometry.solid import Solid

        bd = require_build123d("SlwInterface")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        tol = resolve_profile(profile)
        depth = self.interlock_depth + tol.slip.axial
        r = self.pilot_diameter / 2.0 + tol.slip.radial
        return Solid.from_native(
            bd.Pos(0.0, 0.0, -_POCKET_ENTRY_OVERCUT)
            * bd.Cylinder(
                radius=r,
                height=depth + _POCKET_ENTRY_OVERCUT,
                align=align_min,
            )
        )

    def build_barrel_boss_ring(
        self,
        web_thickness: float,
        profile: ProfileSpec = None,
    ) -> Solid:
        from vibe_cading._b123d_utils import require_build123d
        from vibe_cading.geometry.solid import Solid

        bd = require_build123d("SlwInterface")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        tol = resolve_profile(profile)
        return Solid.from_native(
            bd.Cylinder(
                radius=self.barrel_boss_radius + tol.slip.radial,
                height=web_thickness,
                align=align_min,
            )
        )

    def check_hex_clearance(
        self,
        hex_across_flats: float,
        profile: ProfileSpec = None,
    ) -> tuple[bool, float]:
        tol = resolve_profile(profile)
        hex_flat_r = hex_across_flats / 2.0 + tol.free.radial
        hex_corner_r = hex_flat_r / math.cos(math.radians(30.0))
        bolt_feature_r = self.bolt_tap_diameter(tol) / 2.0

        wall_to_bolt = (self.bolt_circle_diameter / 2.0) - bolt_feature_r - hex_flat_r
        wall_to_outer = self.flange_radius - hex_corner_r
        min_wall = min(wall_to_bolt, wall_to_outer)
        return (min_wall >= _MIN_COPLANAR_HEX_WALL, min_wall)


HUB_INTERFACES: dict[str, type[HubInterface]] = {
    "basher_5bolt": Basher5BoltInterface,
    "basher_6bolt": Basher6BoltInterface,
    "slw": SlwInterface,
}


def resolve_hub_interface(spec: str | HubInterface) -> HubInterface:
    """Resolve a hub interface name string or validate a :class:`HubInterface`."""
    if isinstance(spec, str):
        key = spec.lower()
        if key not in HUB_INTERFACES:
            raise ValueError(
                f"Unknown hub_interface {spec!r}. "
                f"Available: {sorted(HUB_INTERFACES.keys())}"
            )
        return HUB_INTERFACES[key]()
    if not isinstance(spec, HubInterface):
        raise TypeError(
            f"hub_interface must be a registry name or HubInterface implementation "
            f"(got {type(spec).__name__})"
        )
    return spec


def cut_bolt_clearance_circle(
    part: Solid,
    hub_interface: HubInterfaceSpec,
    depth: float,
    profile: ProfileSpec = None,
) -> Solid:
    """Cut the hub interface's through-bolt clearance pattern using ``ClearanceHole``."""
    from vibe_cading.mechanical.holes import ClearanceHole

    tol = resolve_profile(profile)
    hole = ClearanceHole(
        diameter=hub_interface.nominal_bolt_clearance_diameter,
        depth=depth,
        profile=tol,
    )
    cutter = hole.to_cutter(profile=tol)
    for cx, cy in hub_interface.bolt_positions():
        part = part.cut(cutter.translate((cx, cy, depth)))
    return part


def cut_bolt_counterbore_circle(
    part: Solid,
    hub_interface: HubInterfaceSpec,
    entry_z: float,
    shaft_depth: float,
    profile: ProfileSpec = None,
) -> Solid:
    """Cut front-entry counterbored bolt holes using ``CounterboreHole``."""
    from vibe_cading.mechanical.holes import CounterboreHole

    tol = resolve_profile(profile)
    hole = CounterboreHole(
        shaft_diameter=hub_interface.nominal_bolt_clearance_diameter,
        shaft_depth=shaft_depth,
        head_diameter=hub_interface.nominal_bolt_head_diameter,
        head_depth=hub_interface.nominal_bolt_head_depth,
        head_type="cylinder",
        profile=tol,
    )
    cutter = hole.to_cutter(profile=tol)
    for cx, cy in hub_interface.bolt_positions():
        part = part.cut(cutter.translate((cx, cy, entry_z)))
    return part
