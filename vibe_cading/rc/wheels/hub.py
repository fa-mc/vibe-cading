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

"""Replaceable RC wheel hub (axle hex drive + configurable wheel offset).

Coordinate system
-----------------
* Rotation axis: ``Z`` (centred at ``X = 0, Y = 0``).
* ``Z = 0``: Rim–Hub mating shoulder plane.
* ``-Z``: inboard hub body extending to ``Z = -hub_thickness`` (hex socket
  opens at ``Z = -hub_thickness``).
* ``+Z``: positive torque interlock / center pilot projecting into the Rim's
  rear mating recess to ``Z = +hub_interface.interlock_depth``.

Axle-nut clamping & fasteners
-----------------------------
* Six front-entry screws enter through the rim show face and self-tap directly
  into the Hub (6× M3 on ``basher_6bolt``, 6× 4-40 on ``slw`` / off-the-shelf
  CNC aluminium SLW hubs).
* The Rim opens to a ``Ø 12.2 mm`` (``basher_6bolt``) or ``Ø 11.2 mm``
  (``slw``) center wrench bore so the M4 flanged wheel locknut seats directly on
  the Hub across an invariant ``3.2 mm`` axial clamping floor above the axle hex
  roof (raised central nut boss at low/zero offsets, coaxial nut well at high
  positive offsets) around the ``Ø 5.2 mm`` stub-axle pass-through bore.
"""

from __future__ import annotations

import math
from typing import Any, Literal

import cadquery as cq

from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece
from vibe_cading.rc.wheels.hub_interfaces import (
    HubInterface,
    resolve_hub_interface,
)
from vibe_cading.rc.wheels.specs import (
    WheelSpec,
    resolve_wheel_spec,
    validate_spec_with_hub,
)

# Minimum structural guardrails (mm)
_MIN_HUB_HEX_ROOF: float = 1.8
_MIN_HUB_THICKNESS: float = 5.0
_MIN_STEPPED_THREAD_ENGAGEMENT: float = 5.0
_STEPPED_BOLT_TO_HEX_GAP: float = 1.5
_MAX_COPLANAR_SCREW_DEPTH_BELOW_DATUM: float = 9.0
_TARGET_AXLE_CLAMP_FLOOR: float = 3.2
_NUT_BOSS_RADIAL_CLEARANCE: float = 0.10
_NUT_SEAT_STEP_DEADBAND: float = 0.05
_INTERLOCK_UNION_OVERLAP: float = 0.5
_CUT_OVERCUT: float = 0.5


class WheelHub:
    """Parametric replaceable hex hub for the 2-piece RC wheel.

    Origin ``(0, 0, 0)`` lies on the rotation axis at the Rim–Hub mating
    shoulder plane. The M4 wheel locknut seats directly on the Hub at
    ``nut_seat_z`` (invariant ``3.2 mm`` axial clamping floor above the axle
    hex roof across all wheel offsets).

    Parameters
    ----------
    hex_across_flats : float
        Axle hex flat-to-flat size in mm (default ``14.0``; supports ``12.0``,
        ``14.0``, or custom sizes).
    wheel_offset : float
        Track offset in mm relative to rim mid-plane (default ``0.0``).
        Positive values widen vehicle track; negative values tuck the wheel in.
    hub_height : float | None
        Direct inboard hub body height (length) in mm measured from the
        ``Z = 0`` Rim–Hub mating shoulder to the hex back face (default
        ``None``, deriving ``-z_mid() + wheel_offset``). Matches Vanquish SLW
        style hub sizing; mutually exclusive with a non-zero ``wheel_offset``.
    hex_depth : float | None
        Nominal axle hex socket depth in mm (default ``None``, using
        ``hub_interface.default_hex_depth``: ``5.5`` on ``"basher_6bolt"``,
        ``4.5`` on ``"slw"``).
    hub_interface : str | HubInterface
        Wheel-side mounting standard (``"basher_6bolt"`` or ``"slw"``, or custom).
    preset : str
        Wheel preset supplying the zero-offset mid-plane reference
        (default ``"2.2_mt"``).
    axle_bore_diameter : float
        Nominal stub-axle clearance bore diameter in mm (default ``5.2`` for a
        standard 5 mm / M4 RC stub axle).
    spec : WheelSpec | None
        Optional explicit :class:`WheelSpec`.
    profile : ProfileSpec
        Tolerance profile name or instance.
    **spec_overrides
        Optional individual :class:`WheelSpec` field overrides.
    """

    def __init__(
        self,
        hex_across_flats: float = 14.0,
        wheel_offset: float = 0.0,
        hub_height: float | None = None,
        hex_depth: float | None = None,
        hub_interface: str | HubInterface = "basher_6bolt",
        preset: Literal[
            "2.2_mt",
            "2.2_buggy_rear",
            "2.2_crawler",
            "1.9_crawler",
            "2.8_mt",
            "2.2_3.0_sct",
        ] = "2.2_mt",
        axle_bore_diameter: float = 5.2,
        spec: WheelSpec | None = None,
        profile: ProfileSpec = None,
        **spec_overrides: Any,
    ) -> None:
        if hub_height is not None and hub_height <= 0:
            raise ValueError("hub_height must be positive")
        if hub_height is not None and abs(wheel_offset) > 1e-9:
            raise ValueError(
                "Pass either 'hub_height' or a non-zero 'wheel_offset', not both."
            )
        if (
            hex_across_flats <= 0
            or (hex_depth is not None and hex_depth <= 0)
            or axle_bore_diameter <= 0
        ):
            raise ValueError(
                "hex_across_flats, hex_depth, and axle_bore_diameter must be positive"
            )
        if axle_bore_diameter >= hex_across_flats:
            raise ValueError(
                f"axle_bore_diameter ({axle_bore_diameter} mm) must be smaller "
                f"than hex_across_flats ({hex_across_flats} mm)"
            )
        self._spec = resolve_wheel_spec(
            preset=preset, spec=spec, overrides=spec_overrides
        )
        self._hub = resolve_hub_interface(hub_interface)
        validate_spec_with_hub(self._spec, self._hub)

        resolved_hex_depth = (
            self._hub.default_hex_depth if hex_depth is None else float(hex_depth)
        )
        if resolved_hex_depth <= 0:
            raise ValueError("hex_depth must be positive")

        self.hex_across_flats = float(hex_across_flats)
        self.hex_depth = resolved_hex_depth
        self.axle_bore_diameter = float(axle_bore_diameter)
        self._prof = resolve_profile(profile)

        # Derive axial stack (inboard hex open at hex_back_z; roof bounded by hub.max_hex_roof_z)
        if hub_height is not None:
            self._hub_thickness = float(hub_height)
            self._hex_back_z = -self._hub_thickness
            self.wheel_offset = self._hub_thickness + self._spec.z_mid()
        else:
            self.wheel_offset = float(wheel_offset)
            self._hex_back_z = self._spec.z_mid() - self.wheel_offset
            self._hub_thickness = -self._hex_back_z
        self._hex_floor_z = self._hex_back_z + self.hex_depth
        self._hex_roof_z = self._hex_floor_z + self._prof.free.axial
        self._nut_seat_z = self._hex_roof_z + _TARGET_AXLE_CLAMP_FLOOR

        hub_hex_roof = self._hub.interlock_depth - self._hex_roof_z
        if (
            self._hex_roof_z > self._hub.max_hex_roof_z + 1e-9
            or hub_hex_roof < _MIN_HUB_HEX_ROOF
        ):
            raise ValueError(
                f"wheel_offset={self.wheel_offset} mm with hex_depth={self.hex_depth} mm "
                f"places hex roof at Z={self._hex_roof_z:.2f} mm "
                f"(max={self._hub.max_hex_roof_z:.2f} mm, "
                f"hub_hex_roof={hub_hex_roof:.2f} mm). Increase wheel_offset or "
                f"reduce hex_depth."
            )
        if self._hub_thickness < _MIN_HUB_THICKNESS:
            raise ValueError(
                f"Derived hub_thickness ({self._hub_thickness:.2f} mm) is below "
                f"minimum {_MIN_HUB_THICKNESS:.2f} mm for hex socket depth."
            )

        self._fits_coplanar, self._min_hex_wall = self._hub.check_hex_clearance(
            self.hex_across_flats,
            profile=self._prof,
        )
        if not self._fits_coplanar:
            z_bolt_bottom = self._hex_roof_z + _STEPPED_BOLT_TO_HEX_GAP
            # Measure actual solid engagement from bolt_entry_z (0.0 on SLW
            # flange, +2.8 on Basher6Bolt lobes), never open air above flange.
            max_stepped_engagement = self._hub.bolt_entry_z - z_bolt_bottom
            if max_stepped_engagement < _MIN_STEPPED_THREAD_ENGAGEMENT:
                needed_extra = _MIN_STEPPED_THREAD_ENGAGEMENT - max_stepped_engagement
                raise ValueError(
                    f"hex_across_flats={self.hex_across_flats} mm does not fit "
                    f"coplanar inside {self._hub.name!r} (wall={self._min_hex_wall:.2f} mm) "
                    f"and wheel_offset={self.wheel_offset} mm leaves only "
                    f"{max_stepped_engagement:.2f} mm stepped bolt engagement "
                    f"(increase wheel_offset by at least {needed_extra:.1f} mm)."
                )

        self._solid = self._build()

    @property
    def hub_thickness(self) -> float:
        """Total inboard axial thickness of the hub below ``Z = 0`` (mm)."""
        return self._hub_thickness

    @property
    def hub_height(self) -> float:
        """Direct inboard hub height (length) below ``Z = 0`` (mm)."""
        return self._hub_thickness

    @property
    def fits_coplanar(self) -> bool:
        """Whether the hex socket nests radially inside the bolt circle."""
        return self._fits_coplanar

    @property
    def nut_seat_z(self) -> float:
        """Axial M4 locknut seating plane relative to ``Z = 0`` (mm)."""
        return self._nut_seat_z

    def _build(self) -> Solid:
        tol = self._prof
        body = self._hub.build_hub_body(self._hub_thickness).to_cadquery()
        interlock = self._hub.build_hub_interlock(
            overlap=_INTERLOCK_UNION_OVERLAP
        ).to_cadquery()
        part = body.union(interlock)

        # Keep an invariant 3.2 mm M4 axle-nut clamping floor above the hex roof:
        # extrude a central nut boss when nut_seat_z > interlock_depth (low offsets),
        # or cut a coaxial nut well when nut_seat_z < interlock_depth (high offsets).
        if self._nut_seat_z > self._hub.interlock_depth + _NUT_SEAT_STEP_DEADBAND:
            boss_r = self._hub.center_bore_diameter / 2.0 - _NUT_BOSS_RADIAL_CLEARANCE
            boss_z0 = self._hub.interlock_depth - _INTERLOCK_UNION_OVERLAP
            nut_boss = (
                cq.Workplane("XY", origin=(0, 0, boss_z0))
                .circle(boss_r)
                .extrude(self._nut_seat_z - boss_z0)
            )
            part = part.union(nut_boss)
        elif self._nut_seat_z < self._hub.interlock_depth - _NUT_SEAT_STEP_DEADBAND:
            well_r = self._hub.hub_nut_well_diameter / 2.0 + tol.free.radial
            well_h = self._hub.interlock_depth + _CUT_OVERCUT - self._nut_seat_z
            nut_well = (
                cq.Workplane("XY", origin=(0, 0, self._nut_seat_z))
                .circle(well_r)
                .extrude(well_h)
            )
            part = part.cut(nut_well)

        # If hex does not fit coplanar (e.g. 14 mm hex on front-entry SLW), ensure
        # the stepped rear hex collar has at least 2.0 mm radial wall around corners.
        hex_af_printed = self.hex_across_flats + 2.0 * tol.free.radial
        hex_circumdia = hex_af_printed / math.cos(math.radians(30.0))
        hex_corner_r = hex_circumdia / 2.0
        if not self._fits_coplanar:
            collar_r = hex_corner_r + 2.0
            collar_h = self._hub_thickness + self._hex_roof_z + _STEPPED_BOLT_TO_HEX_GAP
            collar = (
                cq.Workplane("XY", origin=(0, 0, -self._hub_thickness))
                .circle(collar_r)
                .extrude(collar_h)
            )
            part = part.union(collar)

        # 1. Through axle clearance bore (must punch through raised nut boss too)
        axle_r = self.axle_bore_diameter / 2.0 + tol.free.radial
        top_z = max(self._hub.interlock_depth, self._nut_seat_z)
        part = part.cut(
            cq.Workplane("XY", origin=(0, 0, -self._hub_thickness - _CUT_OVERCUT))
            .circle(axle_r)
            .extrude(self._hub_thickness + top_z + 2.0 * _CUT_OVERCUT)
        )

        # 2. Rear axle hex socket (CadQuery polygon(6) vertices at 0/60/... deg
        # automatically clock the hex flats at 30/90/... opposite the 6 bolts!)
        hex_cutter = (
            cq.Workplane("XY", origin=(0, 0, -self._hub_thickness - _CUT_OVERCUT))
            .polygon(6, hex_circumdia)
            .extrude(self.hex_depth + tol.free.axial + _CUT_OVERCUT)
        )
        part = part.cut(hex_cutter)

        # 3. Front-entry direct-tap bolt bores
        tap_r = self._hub.bolt_tap_diameter(tol) / 2.0
        if self._fits_coplanar:
            screw_depth_below_datum = min(
                self._hub_thickness - 1.0, _MAX_COPLANAR_SCREW_DEPTH_BELOW_DATUM
            )
            z_hole_bottom = -screw_depth_below_datum
        else:
            z_hole_bottom = max(
                self._hex_roof_z + _STEPPED_BOLT_TO_HEX_GAP,
                -_MAX_COPLANAR_SCREW_DEPTH_BELOW_DATUM,
            )
        hole_len = (self._hub.bolt_entry_z - z_hole_bottom) + _CUT_OVERCUT
        for cx, cy in self._hub.bolt_positions():
            part = part.cut(
                cq.Workplane("XY", origin=(cx, cy, z_hole_bottom))
                .circle(tap_r)
                .extrude(hole_len)
            )

        assert len(part.solids().vals()) == 1, (
            f"WheelHub: expected single contiguous solid, got "
            f"{len(part.solids().vals())} pieces"
        )
        return Solid.from_native(part)

    @property
    def solid(self) -> Solid:
        """The single-solid hub geometry. ``Z = 0`` is the Rim–Hub mating shoulder."""
        return self._solid

    @classmethod
    def demo(cls, **kwargs: Any) -> list[AssemblyPiece]:
        """Side-by-side comparison of 12 mm & 14 mm Basher6Bolt and 12 mm SLW hubs."""
        hub_b12 = cls(hex_across_flats=12.0, hub_interface="basher_6bolt")
        hub_b14 = cls(hex_across_flats=14.0, hub_interface="basher_6bolt")
        hub_slw = cls(hex_across_flats=12.0, hub_interface="slw")
        return [
            (hub_b12.solid.translate((-40.0, 0.0, 0.0)), "Basher6Bolt_12mm", "royalblue"),
            (hub_b14.solid, "Basher6Bolt_14mm", "darkorange"),
            (hub_slw.solid.translate((40.0, 0.0, 0.0)), "SLW_12mm", "seagreen"),
        ]
