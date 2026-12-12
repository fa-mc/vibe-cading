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

"""Genuine Tamiya Monster Beetle–inspired flat recessed RC wheel face.

Coordinate system
-----------------
* Rotation axis: ``Z`` (centred at ``X = 0, Y = 0``).
* ``Z = 0``: Barrel–Hub mating plane (bottom of the monolithic structural web).
* ``+Z``: outboard show face rising to ``Z = spec.web_thickness`` (with a raised
  central lug-bolt collar rising ``+collar_height`` above the flat dish floor).

Design features
---------------
* Monolithic deep-dish face designed to fuse seamlessly into
  :class:`~vibe_cading.rc.wheels.rim.WheelRim` while staying decoupled via the
  :class:`~vibe_cading.rc.wheels.faces.protocol.WheelFace` protocol.
* **6 outer half-circle cutouts** flush against the inner rim wall at
  ``30°, 90°, ...`` plus **6 staggered inner full round holes** at ``0°, 60°, ...``,
  matching the original Tamiya Monster Beetle silhouette.
* **6 functional front-entry lug bolts** (``M3`` on ``basher_6bolt``, ``4-40``
  on ``slw``) through clean ``Ø 3.80 mm`` bore holes (``recess_bolts=False`` by
  default so scale heads sit proud like genuine rims; set ``recess_bolts=True``
  to counterbore), surrounding a ``Ø 5.2 mm`` M4/5 mm stub-axle pass-through bore.
"""

from __future__ import annotations

import math
from typing import Any, Literal

import cadquery as cq

from vibe_cading.print_settings import ToleranceProfile
from vibe_cading.rc.wheels.hub_interfaces import (
    HubInterface,
    cut_bolt_clearance_circle,
    cut_bolt_counterbore_circle,
    resolve_hub_interface,
    resolve_profile,
)
from vibe_cading.rc.wheels.specs import (
    WheelSpec,
    resolve_wheel_spec,
    validate_spec_with_hub,
)

# Overcut for through-cutouts in the structural web disc.
_CUTOUT_OVERCUT: float = 2.0
# Minimum solid clamping flange (mm) below counterbore seat above rear hub pocket.
_MIN_CLAMPING_FLANGE: float = 1.5


class MonsterBeetleFace:
    """Authentic Monster Beetle 6-half-circle + 6-round-hole wheel face.

    Origin ``(0, 0, 0)`` lies on the rotation axis at the Barrel–Hub mating
    plane. Calls :meth:`build_web_solid` to supply the structural face web
    fused monolithically into :class:`WheelRim`.

    Parameters
    ----------
    preset : str
        Named category preset from :data:`WHEEL_PRESETS` (default ``"2.2_mt"``).
    hub_interface : str | HubInterface
        Hub mounting standard (``"basher_6bolt"`` or ``"slw"``, or custom).
    hole_count : int
        Number of cutouts per ring (default ``6``, yielding 6 outer half-circles
        and 6 staggered inner full round holes; pass ``0`` for a solid dish).
    outer_hole_diameter : float | None
        Diameter of the outer semicircular rim-wall cutouts in mm. ``None``
        scales proportionally (10.60 mm on ``2.2_mt``); pass ``0.0`` to omit.
    inner_hole_diameter : float | None
        Diameter of the inner staggered full round cutouts in mm. ``None``
        scales proportionally (6.40 mm on ``2.2_mt`` at ``R = 15.80 mm``); pass
        ``0.0`` to omit.
    collar_height : float
        Height of an optional raised central lug-bolt collar above the dish
        floor in mm (default ``0.0`` for flush M3/nut seating matching the
        genuine flat Tamiya Monster Beetle dish).
    recess_bolts : bool
        If ``True``, cut cylindrical head counterbores around the front lug
        bolts (requires thicker web); default ``False`` drills clean
        through-clearance bores so proud scale heads clamp on the flat face.
    spec : WheelSpec | None
        Optional explicit :class:`WheelSpec`.
    profile : ToleranceProfile | str | None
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
        hole_count: int = 6,
        outer_hole_diameter: float | None = None,
        inner_hole_diameter: float | None = None,
        collar_height: float = 0.0,
        recess_bolts: bool = False,
        spec: WheelSpec | None = None,
        profile: ToleranceProfile | str | None = None,
        **spec_overrides: Any,
    ) -> None:
        if hole_count < 0:
            raise ValueError("hole_count must be >= 0")
        if outer_hole_diameter is not None and outer_hole_diameter < 0:
            raise ValueError("outer_hole_diameter must be >= 0")
        if inner_hole_diameter is not None and inner_hole_diameter < 0:
            raise ValueError("inner_hole_diameter must be >= 0")
        if collar_height < 0.0:
            raise ValueError("collar_height must be >= 0.0")

        self._spec = resolve_wheel_spec(
            preset=preset, spec=spec, overrides=spec_overrides
        )
        self._hub = resolve_hub_interface(hub_interface)
        validate_spec_with_hub(self._spec, self._hub)

        if self._spec.web_thickness + collar_height >= self._spec.front_projection - 0.5:
            raise ValueError(
                f"web_thickness + collar_height "
                f"({self._spec.web_thickness + collar_height:.2f} mm) must leave "
                f"at least 0.5 mm dish clearance below front_projection "
                f"({self._spec.front_projection:.2f} mm)"
            )

        self._prof = resolve_profile(profile)
        self.hole_count = int(hole_count)
        self.outer_hole_diameter = outer_hole_diameter
        self.inner_hole_diameter = inner_hole_diameter
        self.collar_height = float(collar_height)
        self.recess_bolts = bool(recess_bolts)
        if self.recess_bolts:
            _, head_depth = self._hub.bolt_head_dims(self._prof)
            cbore_floor_z = self._spec.web_thickness + collar_height - head_depth
            pocket_ceil_z = self._hub.interlock_depth + self._prof.slip.axial
            if cbore_floor_z - pocket_ceil_z < _MIN_CLAMPING_FLANGE:
                raise ValueError(
                    f"Front lug counterbore floor ({cbore_floor_z:.2f} mm) leaves "
                    f"only {cbore_floor_z - pocket_ceil_z:.2f} mm solid flange above "
                    f"hub interlock pocket ({pocket_ceil_z:.2f} mm; requires >= "
                    f"{_MIN_CLAMPING_FLANGE:.2f} mm)"
                )

        self._solid = self.build_web_solid(outer_overlap=0.0, rear_gusset=None)
        assert len(self._solid.solids().vals()) == 1, (
            f"MonsterBeetleFace: expected single contiguous solid, got "
            f"{len(self._solid.solids().vals())} pieces"
        )

    @property
    def spec(self) -> WheelSpec:
        """Resolved :class:`WheelSpec` governing face envelope."""
        return self._spec

    @property
    def hub_interface(self) -> HubInterface:
        """Resolved :class:`HubInterface` for the bolt pattern."""
        return self._hub

    def build_web_solid(
        self,
        outer_overlap: float = 0.6,
        rear_gusset: cq.Workplane | None = None,
    ) -> cq.Workplane:
        """Build the monolithic face web spanning ``Z ∈ [0, web_thickness + collar_height]``."""
        s = self._spec
        tol = self._prof

        r_in = s.outer_inner_radius()
        r_disc = r_in + outer_overlap
        t = s.web_thickness
        h_col = self.collar_height

        r_center_bore = self._hub.center_bore_diameter / 2.0 + tol.free.radial
        r_bolt = self._hub.bolt_circle_diameter / 2.0
        head_dia, _ = self._hub.bolt_head_dims(tol)
        r_cbore = head_dia / 2.0
        bolt_outer_r = r_bolt + r_cbore
        r_collar_top = max(
            r_center_bore + 2.2,
            bolt_outer_r + 0.20,
        )
        r_collar_outer = r_collar_top + 0.35

        if h_col > 0.0:
            pts = [
                (r_center_bore, 0.0),
                (r_disc, 0.0),
                (r_disc, t),
                (r_collar_outer, t),
                (r_collar_top, t + h_col),
                (r_center_bore, t + h_col),
            ]
        else:
            pts = [
                (r_center_bore, 0.0),
                (r_disc, 0.0),
                (r_disc, t),
                (r_center_bore, t),
            ]

        part = (
            cq.Workplane("XZ")
            .polyline(pts)
            .close()
            .revolve(360, (0, 0, 0), (0, 1, 0))
        )

        if rear_gusset is not None:
            part = part.union(rear_gusset)

        # Dual Monster Beetle cutout rings cut BEFORE barrel shell union so
        # outer half-circles terminate flush against the unbroken inner barrel wall.
        if self.hole_count > 0:
            pitch_deg = 360.0 / self.hole_count
            half_pitch = pitch_deg / 2.0
            ang_offset = self._hub.bolt_angle_offset_deg
            cut_z0 = -(s.rear_gusset_size + _CUTOUT_OVERCUT)
            cut_h = (t + h_col) - cut_z0 + _CUTOUT_OVERCUT

            outer_dia_ref = min(
                (r_in - bolt_outer_r - 2.0) * 1.45,
                r_in * 0.438,
                13.8,
            )
            if self.outer_hole_diameter is None or self.outer_hole_diameter > 0:
                default_outer_dia = round(outer_dia_ref, 2)
                outer_dia = (
                    default_outer_dia
                    if self.outer_hole_diameter is None
                    else float(self.outer_hole_diameter)
                )
                # Center outer semicircles right on the inner barrel wall R_in
                # so the cutout arcs meet the wall flush with zero setback.
                outer_center_r = r_in
                inner_edge = outer_center_r - outer_dia / 2.0
                if inner_edge <= bolt_outer_r + 0.8 or (
                    h_col > 0.0 and inner_edge <= r_collar_outer + 0.4
                ):
                    raise ValueError(
                        f"outer_hole_diameter ({outer_dia} mm) clips lug bolt circle"
                    )
                for i in range(self.hole_count):
                    ang = math.radians(ang_offset + i * pitch_deg)
                    part = part.cut(
                        cq.Workplane(
                            "XY",
                            origin=(
                                outer_center_r * math.cos(ang),
                                outer_center_r * math.sin(ang),
                                cut_z0,
                            ),
                        )
                        .circle(outer_dia / 2.0)
                        .extrude(cut_h)
                    )

            if self.inner_hole_diameter is None or self.inner_hole_diameter > 0:
                inner_r_pitch = round(r_in * 0.653, 3)
                if h_col > 0.0:
                    inner_r_pitch = max(inner_r_pitch, r_collar_outer + 2.4)
                half_rad = math.radians(half_pitch)
                r_pocket_lobe = getattr(self._hub, "lobe_radius", 0.0) + tol.slip.radial
                r_bolt_keepout = max(r_cbore, r_pocket_lobe)
                dist_to_bolt = math.hypot(
                    inner_r_pitch - r_bolt * math.cos(half_rad),
                    r_bolt * math.sin(half_rad),
                )
                max_from_bolt = max(1.0, (dist_to_bolt - r_bolt_keepout - 1.5) * 2.0)
                default_pocket_r = (
                    getattr(
                        self._hub,
                        "pilot_diameter",
                        self._hub.center_bore_diameter + 2.0,
                    )
                    / 2.0
                )
                r_valley_keepout = max(
                    r_center_bore + 1.5,
                    getattr(self._hub, "valley_radius", default_pocket_r)
                    + tol.slip.radial,
                )
                if h_col > 0.0:
                    r_valley_keepout = max(r_valley_keepout, r_collar_outer)
                max_from_valley = max(1.0, (inner_r_pitch - r_valley_keepout - 1.2) * 2.0)
                max_from_wall = max(1.0, (r_in - inner_r_pitch - 2.2) * 2.0)
                default_inner_dia = round(
                    min(
                        r_in * 0.2645,
                        max_from_bolt,
                        max_from_valley,
                        max_from_wall,
                        8.5,
                    ),
                    2,
                )
                inner_dia = (
                    default_inner_dia
                    if self.inner_hole_diameter is None
                    else float(self.inner_hole_diameter)
                )
                if dist_to_bolt - inner_dia / 2.0 < r_bolt_keepout + 0.5:
                    raise ValueError(
                        f"inner_hole_diameter ({inner_dia} mm) clips bolt counterbore / clutch lobe"
                    )
                if inner_r_pitch - inner_dia / 2.0 < r_valley_keepout + 0.5:
                    raise ValueError(
                        f"inner_hole_diameter ({inner_dia} mm) clips center bore / collar"
                    )
                if inner_r_pitch + inner_dia / 2.0 > r_in - 1.2:
                    raise ValueError(
                        f"inner_hole_diameter ({inner_dia} mm) clips inner barrel wall"
                    )
                for i in range(self.hole_count):
                    ang = math.radians(ang_offset - half_pitch + i * pitch_deg)
                    part = part.cut(
                        cq.Workplane(
                            "XY",
                            origin=(
                                inner_r_pitch * math.cos(ang),
                                inner_r_pitch * math.sin(ang),
                                cut_z0,
                            ),
                        )
                        .circle(inner_dia / 2.0)
                        .extrude(cut_h)
                    )

        # Functional front-entry lug-bolt bores (proud heads by default, or counterbored)
        entry_z = t + h_col
        if self.recess_bolts:
            part = cut_bolt_counterbore_circle(
                part, self._hub, entry_z=entry_z, shaft_depth=entry_z, profile=tol
            )
        else:
            part = cut_bolt_clearance_circle(
                part, self._hub, depth=entry_z, profile=tol
            )
        return part

    @property
    def solid(self) -> cq.Workplane:
        """Standalone CadQuery solid of the face disc (``Z = 0`` bottom datum)."""
        return self._solid
