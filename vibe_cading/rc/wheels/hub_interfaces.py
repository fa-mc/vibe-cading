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

"""Replaceable hub-to-wheel interface protocols and standard implementations.

Defines the :class:`HubInterfaceSpec` (pure-data/pure-math) and
:class:`HubInterface` (geometry-builder) runtime-checkable protocols and two
concrete mounting standards:

* :class:`Basher6BoltInterface` (``"basher_6bolt"``): Open metric 6× M3 pattern
  on a 21.0 mm bolt circle with a 2.8 mm deep 6-lobe scalloped positive torque
  clutch and a Ø 12.2 mm center wrench bore so the M4 wheel locknut seats
  directly on the replaceable hub. Carries basher drive torque without putting
  bolts in shear and fits both 12 mm and 14 mm hex drives coplanar inside the
  hub body.
* :class:`SlwInterface` (``"slw"``): Vanquish SLW compatible 6× 4-40 pattern on
  a 0.666" (16.92 mm) bolt circle with a 0.500" (12.70 mm) hub-centric pilot.

Coordinate convention
---------------------
``Z = 0`` is the Barrel–Hub mating shoulder plane.
* :meth:`HubInterface.build_hub_body` spans ``Z ∈ [-thickness, 0]``.
* :meth:`HubInterface.build_hub_interlock` spans ``Z ∈ [-overlap, +interlock_depth]``.
* :meth:`HubInterface.build_barrel_pocket_cutter` cuts into ``+Z`` from ``Z = 0``
  with an outward entry overcut in ``-Z``.

Backend isolation
-----------------
Importing this module loads zero CAD kernels (no ``cadquery``, ``build123d``,
or ``OCP``). Concrete geometry builders lazily import ``cadquery`` inside their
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


def _build_six_lobe_prism(
    z0: float,
    height: float,
    bcd: float,
    lobe_radius: float,
    valley_radius: float,
    angle_offset_deg: float,
    radial_offset: float = 0.0,
) -> Solid:
    """Build a 3D scalloped 6-lobe prism spanning ``[z0, z0 + height]``."""
    import cadquery as cq

    from vibe_cading.geometry.solid import Solid

    r_bolt = bcd / 2.0
    r_val = valley_radius + radial_offset
    r_lob = lobe_radius + radial_offset

    solid = cq.Workplane("XY", origin=(0, 0, z0)).circle(r_val).extrude(height)
    for i in range(6):
        ang = math.radians(angle_offset_deg + i * 60.0)
        cx = r_bolt * math.cos(ang)
        cy = r_bolt * math.sin(ang)
        lobe = (
            cq.Workplane("XY", origin=(cx, cy, z0))
            .circle(r_lob)
            .extrude(height)
        )
        solid = solid.union(lobe)
    return Solid.from_native(solid)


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
    """Contract between a wheel barrel/face and a replaceable wheel hub."""

    def build_hub_body(self, thickness: float) -> Solid:
        """Outer hub envelope spanning ``Z ∈ [-thickness, 0]``."""
        ...

    def build_hub_interlock(self, overlap: float = 0.5) -> Solid:
        """Positive torque clutch / center pilot spanning ``Z ∈ [-overlap, +interlock_depth]``."""
        ...

    def build_barrel_pocket_cutter(
        self, profile: ProfileSpec = None
    ) -> Solid:
        """Subtractive cutter for the rear mating recess on the Barrel."""
        ...

    def build_barrel_boss_ring(
        self,
        web_thickness: float,
        profile: ProfileSpec = None,
    ) -> Solid:
        """Central structural boss ring of the Barrel web spanning ``Z ∈ [0, web_thickness]``."""
        ...


class Basher6BoltInterface:
    """Open metric 6-bolt basher hub interface with 6-lobe torque interlock.

    Uses six ISO M3 cap screws on a 21.0 mm bolt circle clocked at 30°, 90°, ...,
    330° (opposite the flats of CadQuery's default hexagon) around an open
    Ø 12.2 mm center wrench bore so the M4 wheel locknut seats directly on the
    Hub through the rim center hole. Rotational drive torque is transmitted
    through a 2.8 mm deep 6-lobe scalloped clutch pocket rather than bolt shear.
    """

    name: str = "basher_6bolt"
    bolt_count: int = 6
    bolt_circle_diameter: float = 21.0
    bolt_angle_offset_deg: float = 30.0
    interlock_depth: float = 2.8
    # Bolts pass through the 6-lobe bosses up to Z = +interlock_depth (+2.8 mm)
    bolt_entry_z: float = 2.8
    center_bore_diameter: float = 12.2
    hub_nut_well_diameter: float = 12.2
    default_hex_depth: float = 5.5
    max_hex_roof_z: float = 1.0
    # Hub body lobes wrap the front-entry M3 pilot taps (1.34 mm radius -> 2.51 mm
    # wall), while +Z interlock lobes wrap M3 clearance inside the rim pocket.
    body_lobe_radius: float = 3.85
    lobe_radius: float = 3.05
    valley_radius: float = 10.2
    flange_shoulder_step: float = 0.8
    barrel_boss_wall: float = 1.60
    # Nominal M3 fastener values sourced from METRIC_SIZES["M3"]
    nominal_bolt_clearance_diameter: float = float(METRIC_SIZES["M3"]["clearance"])
    nominal_bolt_head_diameter: float = float(METRIC_SIZES["M3"]["socket_head_dia"])
    nominal_bolt_head_depth: float = float(METRIC_SIZES["M3"]["socket_head_h"])
    # 2.60 mm nominal + press.radial (0.04 on fdm_standard -> 2.68 mm printed)
    # gives crisp self-tapping thread bite in PLA/PETG/TPU 72D without splitting.
    nominal_bolt_tap_diameter: float = 2.60
    min_boss_radius: float = 15.15  # (21.0/2) + 3.05 + 1.60

    def bolt_positions(self) -> list[tuple[float, float]]:
        r = self.bolt_circle_diameter / 2.0
        return [
            (
                r * math.cos(math.radians(self.bolt_angle_offset_deg + i * 60.0)),
                r * math.sin(math.radians(self.bolt_angle_offset_deg + i * 60.0)),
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
        return _build_six_lobe_prism(
            z0=-thickness,
            height=thickness,
            bcd=self.bolt_circle_diameter,
            lobe_radius=self.body_lobe_radius,
            valley_radius=self.valley_radius + self.flange_shoulder_step,
            angle_offset_deg=self.bolt_angle_offset_deg,
            radial_offset=0.0,
        )

    def build_hub_interlock(self, overlap: float = 0.5) -> Solid:
        return _build_six_lobe_prism(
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
        return _build_six_lobe_prism(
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
        return _build_six_lobe_prism(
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

        # Bolts sit at 30/90/... (opposite hex flats); hex corners sit at 0/60/... (valley)
        wall_to_bolt = (self.bolt_circle_diameter / 2.0) - bolt_feature_r - hex_flat_r
        wall_to_valley = (self.valley_radius + self.flange_shoulder_step) - hex_corner_r
        min_wall = min(wall_to_bolt, wall_to_valley)
        return (min_wall >= _MIN_COPLANAR_HEX_WALL, min_wall)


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
        return [
            (
                r * math.cos(math.radians(self.bolt_angle_offset_deg + i * 60.0)),
                r * math.sin(math.radians(self.bolt_angle_offset_deg + i * 60.0)),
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
        import cadquery as cq

        from vibe_cading.geometry.solid import Solid

        return Solid.from_native(
            cq.Workplane("XY", origin=(0, 0, -thickness))
            .circle(self.flange_radius)
            .extrude(thickness)
        )

    def build_hub_interlock(self, overlap: float = 0.5) -> Solid:
        import cadquery as cq

        from vibe_cading.geometry.solid import Solid

        return Solid.from_native(
            cq.Workplane("XY", origin=(0, 0, -overlap))
            .circle(self.pilot_diameter / 2.0)
            .extrude(self.interlock_depth + overlap)
        )

    def build_barrel_pocket_cutter(
        self, profile: ProfileSpec = None
    ) -> Solid:
        import cadquery as cq

        from vibe_cading.geometry.solid import Solid

        tol = resolve_profile(profile)
        depth = self.interlock_depth + tol.slip.axial
        r = self.pilot_diameter / 2.0 + tol.slip.radial
        return Solid.from_native(
            cq.Workplane("XY", origin=(0, 0, -_POCKET_ENTRY_OVERCUT))
            .circle(r)
            .extrude(depth + _POCKET_ENTRY_OVERCUT)
        )

    def build_barrel_boss_ring(
        self,
        web_thickness: float,
        profile: ProfileSpec = None,
    ) -> Solid:
        import cadquery as cq

        from vibe_cading.geometry.solid import Solid

        tol = resolve_profile(profile)
        return Solid.from_native(
            cq.Workplane("XY", origin=(0, 0, 0))
            .circle(self.barrel_boss_radius + tol.slip.radial)
            .extrude(web_thickness)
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
