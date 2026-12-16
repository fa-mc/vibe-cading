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
pocket and optional radial barrel vent holes.
"""

from __future__ import annotations

from typing import Any, Literal

import cadquery as cq

from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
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

# Small radial/axial overlaps for robust OCCT booleans (no coincident-face unions)
_WEB_SHELL_OVERLAP: float = 0.6


class WheelRim:
    """Monolithic 1-piece printable RC wheel rim (barrel + pluggable face).

    Origin ``(0, 0, 0)`` lies on the wheel rotation axis at the Rim–Hub
    mating plane. Fuses a tire-holding outer barrel (2-step glue beads) with
    a :class:`WheelFace` structural web and a rear :class:`HubInterface`
    interlock pocket.

    Parameters
    ----------
    preset : str
        Named category preset from :data:`WHEEL_PRESETS` (default ``"2.2_mt"``).
    hub_interface : str | HubInterface
        Hub mounting standard (``"basher_6bolt"`` or ``"slw"``, or a custom
        :class:`HubInterface` instance).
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

    def _build_shell(self) -> cq.Workplane:
        """Build the revolved tire-holding outer shell (supports stepped SCT)."""
        s = self._spec
        r_out_bead = s.outer_bead_radius()
        r_out_flange = r_out_bead + s.flange_height
        r_out_groove = r_out_bead - s.bead_groove_depth
        r_out_drum = s.outer_drum_radius()
        r_out_in = s.outer_inner_radius()

        r_in_bead = s.inner_bead_radius()
        r_in_flange = r_in_bead + s.flange_height
        r_in_groove = r_in_bead - s.bead_groove_depth
        r_in_drum = s.inner_drum_radius()
        r_in_in = s.inner_inner_radius()

        z_front = s.front_projection
        z_back = s.z_back()
        end_len = s.flange_thickness + s.bead_groove_width + s.bead_seat_width
        z_back_drum = z_back + end_len
        z_front_drum = z_front - end_len

        # Taper stepped barrels (e.g. 2.2/3.0 SCT) inboard of Z=0 so the web
        # always joins a clean vertical cylinder at r_out_in over Z in [0, web_thickness].
        z_taper_end = min(0.0, z_front_drum)

        pts: list[tuple[float, float]] = [
            (r_in_in, z_back),
            (r_in_flange, z_back),
            (r_in_flange, z_back + s.flange_thickness),
        ]
        if s.bead_groove_width > 0 and s.bead_groove_depth > 0:
            pts.extend([
                (r_in_groove, z_back + s.flange_thickness),
                (r_in_groove, z_back + s.flange_thickness + s.bead_groove_width),
            ])
        pts.extend([
            (r_in_bead, z_back + s.flange_thickness + s.bead_groove_width),
            (r_in_bead, z_back_drum),
            (r_in_drum, z_back_drum),
        ])
        if abs(r_in_drum - r_out_drum) > 1e-6 and z_taper_end > z_back_drum + 1e-6:
            pts.append((r_out_drum, z_taper_end))
        pts.extend([
            (r_out_drum, z_front_drum),
            (r_out_bead, z_front_drum),
            (r_out_bead, z_front - s.flange_thickness - s.bead_groove_width),
        ])
        if s.bead_groove_width > 0 and s.bead_groove_depth > 0:
            pts.extend([
                (r_out_groove, z_front - s.flange_thickness - s.bead_groove_width),
                (r_out_groove, z_front - s.flange_thickness),
            ])
        z_lip_bevel = max(s.web_thickness + 0.5, z_front - s.flange_thickness)
        # Cap the inner lip bevel to <= 45 deg so face-down FDM prints stay support-free.
        r_lip_inner = min(
            r_out_in + (z_front - z_lip_bevel),
            r_out_drum,
            r_out_flange - 2.5,
        )
        if r_lip_inner > r_out_in + 0.2 and z_lip_bevel < z_front - 0.2:
            pts.extend([
                (r_out_flange, z_front - s.flange_thickness),
                (r_out_flange, z_front),
                (r_lip_inner, z_front),
                (r_out_in, z_lip_bevel),
            ])
        else:
            pts.extend([
                (r_out_flange, z_front - s.flange_thickness),
                (r_out_flange, z_front),
                (r_out_in, z_front),
            ])
        if abs(r_in_in - r_out_in) > 1e-6 and z_taper_end > z_back_drum + 1e-6:
            pts.extend([
                (r_out_in, z_taper_end),
                (r_in_in, z_back_drum),
            ])

        return (
            cq.Workplane("XZ")
            .polyline(pts)
            .close()
            .revolve(360, (0, 0, 0), (0, 1, 0))
        )

    def _build_rear_gusset(self) -> Solid | None:
        """Build a 45° rear web-to-barrel gusset ring below ``Z = 0``."""
        s = self._spec
        if s.rear_gusset_size <= 0.0:
            return None

        r_out_in = s.outer_inner_radius()
        r_in_in = s.inner_inner_radius()

        # Keep gusset radially clear of the rear Hub body (with >= 1.0 mm gap)
        hub_body_lobe_r = getattr(
            self._hub,
            "body_lobe_radius",
            self._hub.min_boss_radius - self._hub.bolt_circle_diameter / 2.0,
        )
        hub_clear_r = self._hub.bolt_circle_diameter / 2.0 + hub_body_lobe_r + 1.0
        max_r_g = max(0.0, r_out_in - hub_clear_r)
        max_z_g = max(0.0, abs(s.z_back()) - s.flange_thickness - 1.0)
        g = min(s.rear_gusset_size, max_r_g, max_z_g)
        if g < 0.4:
            return None

        end_len = s.flange_thickness + s.bead_groove_width + s.bead_seat_width
        z_back_drum = s.z_back() + end_len
        z_taper_end = min(0.0, s.front_projection - end_len)
        if abs(r_in_in - r_out_in) > 1e-6 and z_taper_end > z_back_drum + 1e-6:
            t_frac = min(1.0, g / (z_taper_end - z_back_drum))
            r_wall_at_g = r_out_in + t_frac * (r_in_in - r_out_in)
        else:
            r_wall_at_g = r_out_in

        # 5-point XZ profile: overlaps web & barrel wall while forming an exact
        # 45-deg internal chamfer from (r_out_in - g, 0) to (r_wall_at_g, -g).
        pts = [
            (r_out_in - g, 0.0),
            (r_out_in - g, _WEB_SHELL_OVERLAP),
            (r_out_in + _WEB_SHELL_OVERLAP, _WEB_SHELL_OVERLAP),
            (r_wall_at_g + _WEB_SHELL_OVERLAP, -g),
            (r_wall_at_g, -g),
        ]
        return Solid.from_native(
            cq.Workplane("XZ")
            .polyline(pts)
            .close()
            .revolve(360, (0, 0, 0), (0, 1, 0))
        )

    def _build(self) -> Solid:
        s = self._spec
        gusset = self._build_rear_gusset()
        web = self._face.build_web_solid(
            outer_overlap=_WEB_SHELL_OVERLAP, rear_gusset=gusset
        )
        part = self._build_shell().union(web.to_cadquery())

        # Rear HubInterface mating pocket (6-lobe torque clutch or SLW pilot)
        part = part.cut(
            self._hub.build_barrel_pocket_cutter(profile=self._prof).to_cadquery()
        )

        # Optional radial air vent holes through center drum (bounded inboard
        # so extreme custom positive-dish specs never drill the central hub boss)
        if self.vented:
            z_vent = s.z_mid()
            r_inboard = max(1.0, min(s.outer_inner_radius(), s.inner_inner_radius()) - 2.0)
            r_max = max(s.outer_bead_radius(), s.inner_bead_radius()) + s.flange_height + 5.0
            vent_len = r_max - r_inboard
            vent_r = s.vent_hole_diameter / 2.0
            for i in range(s.vent_holes):
                ang_deg = i * (360.0 / s.vent_holes)
                vent = (
                    cq.Workplane("YZ", origin=(r_inboard, 0.0, z_vent))
                    .circle(vent_r)
                    .extrude(vent_len)
                    .rotate((0, 0, 0), (0, 0, 1), ang_deg)
                )
                part = part.cut(vent)

        assert len(part.solids().vals()) == 1, (
            f"WheelRim: expected single contiguous solid, got "
            f"{len(part.solids().vals())} pieces"
        )
        return Solid.from_native(part)

    @property
    def solid(self) -> Solid:
        """The single-solid monolithic rim. ``Z = 0`` is the Rim–Hub mating plane."""
        return self._solid
