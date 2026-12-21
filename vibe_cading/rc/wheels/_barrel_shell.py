# SPDX-License-Identifier: Apache-2.0

"""Shared internal barrel-shell, rear-gusset, and vent-hole geometry helpers.

Reused by both the monolithic 1-piece basher :class:`~vibe_cading.rc.wheels.rim.WheelRim`
and the modular scale load-bearing :class:`~vibe_cading.rc.wheels.core.WheelCore`.
"""

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.rc.wheels.hub_interfaces import HubInterface
from vibe_cading.rc.wheels.specs import WheelSpec

# Small radial/axial overlaps for robust OCCT booleans (no coincident-face unions)
WEB_SHELL_OVERLAP: float = 0.6


def build_barrel_shell(spec: WheelSpec) -> Solid:
    """Build the revolved 2-step glue-bead outer barrel shell (supports stepped SCT)."""
    bd = require_build123d("build_barrel_shell")
    s = spec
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
    # Cap the inner lip bevel to <= 45 deg so vertical FDM prints stay support-free.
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

    wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in pts], close=True)
    return Solid.from_native(
        bd.revolve(bd.Face(wire), axis=bd.Axis.Z, revolution_arc=360.0)
    )


def build_rear_gusset(
    spec: WheelSpec,
    hub_interface: HubInterface,
    max_radial_leg: float | None = None,
) -> Solid | None:
    """Build a 45° rear web-to-barrel gusset ring below ``Z = 0``."""
    s = spec
    if s.rear_gusset_size <= 0.0:
        return None

    r_out_in = s.outer_inner_radius()
    r_in_in = s.inner_inner_radius()

    # Keep gusset radially clear of the rear Hub body (with >= 1.0 mm gap)
    hub_body_lobe_r = getattr(
        hub_interface,
        "body_lobe_radius",
        hub_interface.min_boss_radius - hub_interface.bolt_circle_diameter / 2.0,
    )
    hub_clear_r = hub_interface.bolt_circle_diameter / 2.0 + hub_body_lobe_r + 1.0
    max_r_g = max(0.0, r_out_in - hub_clear_r)
    max_z_g = max(0.0, abs(s.z_back()) - s.flange_thickness - 1.0)
    g = min(s.rear_gusset_size, max_r_g, max_z_g)
    if max_radial_leg is not None:
        # In spoked mode, keep the 45-deg gusset strictly underneath the solid
        # outer perimeter ring so zero wedge or overlap lip projects into windows.
        g = min(g, max_radial_leg)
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
        (r_out_in - g, WEB_SHELL_OVERLAP),
        (r_out_in + WEB_SHELL_OVERLAP, WEB_SHELL_OVERLAP),
        (r_wall_at_g + WEB_SHELL_OVERLAP, -g),
        (r_wall_at_g, -g),
    ]
    bd = require_build123d("build_rear_gusset")
    wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in pts], close=True)
    return Solid.from_native(
        bd.revolve(bd.Face(wire), axis=bd.Axis.Z, revolution_arc=360.0)
    )


def cut_radial_vents(part: Solid, spec: WheelSpec) -> Solid:
    """Cut optional radial air-vent holes through the center drum."""
    bd = require_build123d("cut_radial_vents")
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    s = spec
    z_vent = s.z_mid()
    r_inboard = max(1.0, min(s.outer_inner_radius(), s.inner_inner_radius()) - 2.0)
    r_max = max(s.outer_bead_radius(), s.inner_bead_radius()) + s.flange_height + 5.0
    vent_len = r_max - r_inboard
    vent_r = s.vent_hole_diameter / 2.0
    for i in range(s.vent_holes):
        ang_deg = i * (360.0 / s.vent_holes)
        vent = Solid.from_native(
            bd.Pos(r_inboard, 0.0, z_vent)
            * bd.Rot(0.0, 90.0, 0.0)
            * bd.Cylinder(radius=vent_r, height=vent_len, align=align_min)
        ).rotate("Z", ang_deg)
        part = part.cut(vent)
    return part
