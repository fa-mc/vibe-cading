# SPDX-License-Identifier: Apache-2.0

"""Shared internal geometry helpers for decorative RC wheel faceplates.

Implements the support-free 45°-vaulted closed center hubcap dome
(``center_hole=False``), open center wrench-bore guardrails, and bolt-circle
cuts reused by :class:`~vibe_cading.rc.wheels.faces.mesh.MeshFaceplate` and
:class:`~vibe_cading.rc.wheels.faces.monster_beetle.MonsterBeetleFaceplate`.
"""

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ToleranceProfile
from vibe_cading.rc.wheels.hub_interfaces import (
    HubInterface,
    cut_bolt_clearance_circle,
    cut_bolt_counterbore_circle,
)
from vibe_cading.rc.wheels.specs import WheelSpec

# Structural & DfAM-FDM guardrails (mm)
_AXLE_CLAMP_FLOOR: float = 3.20
_MIN_FACEPLATE_THICKNESS: float = 1.60  # 8 layers at 0.2 mm
_MIN_CLAMPING_FLANGE: float = 1.60
_MIN_OPEN_BORE_CBORE_WALL: float = 1.20
_MIN_CLOSED_CAP_WALL: float = 1.50
_CAP_ROOF_THICKNESS: float = 1.60
_CAP_APEX_RADIUS: float = 2.40      # Ø 4.80 mm <= 10 mm bridge limit; clears Ø 4 mm axle
# Minimum internal headroom above worst-case max_nut_seat_z: 5.0 mm M4 locknut +
# 2.0 mm stub-axle tip + 0.30 mm axial margin = 7.30 mm (lands on 0.2 mm layer grid!).
_CAP_MIN_AXLE_TIP_HEADROOM: float = 7.30
_CAP_HEAD_CLEARANCE: float = 0.25   # beyond free-toleranced socket head OD (>= 0.40 mm physical)
_CAP_MAX_OUTER_RADIUS: float = 7.00
_CAP_BASHER_CAVITY_RADIUS: float = 5.40
_CAP_SLW_CAVITY_RADIUS: float = 4.35
_M4_FLANGE_CAVITY_RADIUS: float = 5.15
_ENTRY_OVERCUT: float = 0.50


def validate_open_bore_recessed_bolts(
    hub_interface: HubInterface,
    tol: ToleranceProfile,
) -> None:
    """Reject ``recess_bolts=True`` when counterbores breach the open center wrench bore."""
    r_bore = hub_interface.center_bore_diameter / 2.0 + tol.free.radial
    head_dia, _ = hub_interface.bolt_head_dims(tol)
    r_head_inner = hub_interface.bolt_circle_diameter / 2.0 - head_dia / 2.0
    cbore_bore_wall = r_head_inner - r_bore
    if cbore_bore_wall < _MIN_OPEN_BORE_CBORE_WALL - 1e-9:
        raise ValueError(
            f"recess_bolts=True with center_hole=True on {hub_interface.name!r} "
            f"leaves only {cbore_bore_wall:.2f} mm radial wall between bolt "
            f"counterbores and open center wrench bore (requires >= "
            f"{_MIN_OPEN_BORE_CBORE_WALL:.2f} mm). Use recess_bolts=False or "
            f"center_hole=False."
        )


def validate_faceplate_thickness(
    spec: WheelSpec,
    hub_interface: HubInterface,
    faceplate_thickness: float,
    recess_bolts: bool,
    tol: ToleranceProfile,
) -> None:
    """Validate faceplate thickness against minimum wall, dish depth, and bolt heads."""
    if faceplate_thickness <= 0.0:
        raise ValueError("faceplate_thickness must be positive")
    if faceplate_thickness < _MIN_FACEPLATE_THICKNESS - 1e-9:
        raise ValueError(
            f"faceplate_thickness ({faceplate_thickness:.2f} mm) must be >= "
            f"{_MIN_FACEPLATE_THICKNESS:.2f} mm for FDM structural stiffness."
        )
    if spec.web_thickness + faceplate_thickness > spec.front_projection + 1e-9:
        max_t = spec.front_projection - spec.web_thickness
        raise ValueError(
            f"web_thickness + faceplate_thickness "
            f"({spec.web_thickness + faceplate_thickness:.2f} mm) exceeds "
            f"front_projection ({spec.front_projection:.2f} mm; max faceplate_thickness "
            f"= {max_t:.2f} mm)."
        )
    if recess_bolts:
        _, head_depth = hub_interface.bolt_head_dims(tol)
        flange = faceplate_thickness - head_depth
        if flange < _MIN_CLAMPING_FLANGE - 1e-9:
            min_t = head_depth + _MIN_CLAMPING_FLANGE
            raise ValueError(
                f"recess_bolts=True leaves only {flange:.2f} mm clamping flange "
                f"under {head_depth:.2f} mm bolt counterbore (requires >= "
                f"{_MIN_CLAMPING_FLANGE:.2f} mm; increase faceplate_thickness to >= {min_t:.2f} mm)."
            )


def build_closed_center_cap(
    spec: WheelSpec,
    hub_interface: HubInterface,
    faceplate_thickness: float,
    recess_bolts: bool,
    tol: ToleranceProfile,
) -> tuple[Solid, Solid]:
    """Build ``(dome_solid, cavity_cutter)`` for a closed center hubcap (``center_hole=False``).

    The internal cavity uses a cylindrical lower bore + 45° conical vault ending
    in a ``Ø 4.80 mm`` flat apex so the faceplate prints 100% support-free flat
    on ``Z = 0`` while clearing a standard M4 flanged wheel locknut and stub axle.
    """
    bd = require_build123d("build_closed_center_cap")
    r_bolt = hub_interface.bolt_circle_diameter / 2.0
    head_dia, head_depth = hub_interface.bolt_head_dims(tol)
    r_head = head_dia / 2.0
    r_clr = hub_interface.bolt_clearance_diameter(tol) / 2.0
    r_head_inner = r_bolt - r_head
    r_clr_inner = r_bolt - r_clr

    r_dome_outer = min(_CAP_MAX_OUTER_RADIUS, r_head_inner - _CAP_HEAD_CLEARANCE)
    max_nut_seat_z = hub_interface.max_hex_roof_z + _AXLE_CLAMP_FLOOR

    if r_dome_outer >= _CAP_BASHER_CAVITY_RADIUS + _MIN_CLOSED_CAP_WALL:
        # Wide bolt circle (e.g. Basher6Bolt / Basher5Bolt): full Ø 10.80 mm flange bore
        r_cav_cyl = _CAP_BASHER_CAVITY_RADIUS
        z_cyl = max(1.60, max_nut_seat_z + 5.60 - spec.web_thickness)
        z_flange = 0.0
    else:
        # Compact bolt circle (e.g. SLW): clears 7 mm hex corners (R=4.04 mm);
        # M4 nut flange normally sits inside the Core center bore below Z=web_thickness.
        r_cav_cyl = _CAP_SLW_CAVITY_RADIUS
        z_cyl = max(1.60, max_nut_seat_z + 4.85 - spec.web_thickness)
        z_flange = max(0.0, max_nut_seat_z + 1.40 - spec.web_thickness)
        if z_flange > 1e-6:
            z_flange_taper_end = z_flange + (_M4_FLANGE_CAVITY_RADIUS - r_cav_cyl)
            if z_flange_taper_end > z_cyl + 1e-9 or z_flange > faceplate_thickness - 0.80:
                raise ValueError(
                    f"Closed center cap on {hub_interface.name!r} with "
                    f"web_thickness={spec.web_thickness:.2f} mm places M4 nut flange "
                    f"too high inside faceplate_thickness={faceplate_thickness:.2f} mm."
                )
            if r_clr_inner - _M4_FLANGE_CAVITY_RADIUS < _MIN_CLOSED_CAP_WALL - 1e-9:
                raise ValueError(
                    f"Closed center cap M4 flange recess on {hub_interface.name!r} "
                    f"leaves < {_MIN_CLOSED_CAP_WALL:.2f} mm wall to bolt bores."
                )

    z_apex_cone = z_cyl + (r_cav_cyl - _CAP_APEX_RADIUS)
    # Extend vertically at R = _CAP_APEX_RADIUS (Ø 4.80 mm <= 10 mm bridge) whenever
    # needed so worst-case max_nut_seat_z + 5.0 mm locknut + 2.0 mm axle tip clears.
    z_cav_top = max(
        z_apex_cone,
        max_nut_seat_z + _CAP_MIN_AXLE_TIP_HEADROOM - spec.web_thickness,
    )

    # Cavity radius at z = faceplate_thickness (where outer wall steps to r_dome_outer)
    if faceplate_thickness <= z_cyl:
        r_cav_at_slab_top = r_cav_cyl
    else:
        r_cav_at_slab_top = max(
            _CAP_APEX_RADIUS, r_cav_cyl - (faceplate_thickness - z_cyl)
        )
    dome_wall = r_dome_outer - r_cav_at_slab_top
    if dome_wall < _MIN_CLOSED_CAP_WALL - 1e-9:
        raise ValueError(
            f"Closed center cap (center_hole=False) on {hub_interface.name!r} with "
            f"web_thickness={spec.web_thickness:.2f} mm and "
            f"faceplate_thickness={faceplate_thickness:.2f} mm leaves only "
            f"{dome_wall:.2f} mm dome wall (requires >= {_MIN_CLOSED_CAP_WALL:.2f} mm). "
            f"Increase web_thickness or faceplate_thickness."
        )

    if recess_bolts:
        z_cbore_floor = faceplate_thickness - head_depth
        if z_cbore_floor <= z_cyl:
            r_cav_at_cbore = r_cav_cyl
        else:
            r_cav_at_cbore = max(
                _CAP_APEX_RADIUS, r_cav_cyl - (z_cbore_floor - z_cyl)
            )
        cbore_wall = r_head_inner - r_cav_at_cbore
        if cbore_wall < 1.35 - 1e-9:
            raise ValueError(
                f"recess_bolts=True with center_hole=False on {hub_interface.name!r} "
                f"leaves only {cbore_wall:.2f} mm wall between bolt counterbore and "
                f"M4 nut cavity (requires >= 1.35 mm)."
            )

    z_top = max(faceplate_thickness, z_cav_top + _CAP_ROOF_THICKNESS)
    bevel = min(1.0, max(0.0, r_dome_outer - (_CAP_APEX_RADIUS + _CAP_ROOF_THICKNESS)))
    bevel = min(bevel, max(0.0, z_top - faceplate_thickness - 0.2))

    # Outer dome solid spans Z ∈ [0, z_top] so union with faceplate slab has full overlap
    if bevel >= 0.2:
        dome_pts = [
            (0.0, 0.0),
            (r_dome_outer, 0.0),
            (r_dome_outer, z_top - bevel),
            (r_dome_outer - bevel, z_top),
            (0.0, z_top),
        ]
    else:
        dome_pts = [
            (0.0, 0.0),
            (r_dome_outer, 0.0),
            (r_dome_outer, z_top),
            (0.0, z_top),
        ]
    dome_wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in dome_pts], close=True)
    dome_solid = Solid.from_native(
        bd.revolve(bd.Face(dome_wire), axis=bd.Axis.Z, revolution_arc=360.0)
    )

    # Internal support-free cavity cutter (entry overcut below Z=0; exact terminal apex;
    # 45-deg self-supporting taper on any lower flange transition so C1/C2 stay clean).
    cav_pts: list[tuple[float, float]] = [(0.0, -_ENTRY_OVERCUT)]
    if z_flange > 1e-6:
        z_flange_taper_end = z_flange + (_M4_FLANGE_CAVITY_RADIUS - r_cav_cyl)
        cav_pts.extend([
            (_M4_FLANGE_CAVITY_RADIUS, -_ENTRY_OVERCUT),
            (_M4_FLANGE_CAVITY_RADIUS, z_flange),
            (r_cav_cyl, z_flange_taper_end),
        ])
    else:
        cav_pts.append((r_cav_cyl, -_ENTRY_OVERCUT))
    if z_cyl > cav_pts[-1][1] + 1e-6:
        cav_pts.append((r_cav_cyl, z_cyl))
    cav_pts.append((_CAP_APEX_RADIUS, z_apex_cone))
    if z_cav_top > z_apex_cone + 1e-6:
        cav_pts.append((_CAP_APEX_RADIUS, z_cav_top))
    cav_pts.append((0.0, z_cav_top))
    cav_wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in cav_pts], close=True)
    cavity_cutter = Solid.from_native(
        bd.revolve(bd.Face(cav_wire), axis=bd.Axis.Z, revolution_arc=360.0)
    )
    return dome_solid, cavity_cutter


def apply_center_feature(
    part: Solid,
    spec: WheelSpec,
    hub_interface: HubInterface,
    faceplate_thickness: float,
    center_hole: bool,
    recess_bolts: bool,
    tol: ToleranceProfile,
) -> Solid:
    """Cut open center wrench bore (``center_hole=True``) or build closed dome cap."""
    if center_hole:
        bd = require_build123d("apply_center_feature")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        r_bore = hub_interface.center_bore_diameter / 2.0 + tol.free.radial
        if recess_bolts:
            validate_open_bore_recessed_bolts(hub_interface, tol)
        bore_cutter = Solid.from_native(
            bd.Pos(0.0, 0.0, -_ENTRY_OVERCUT)
            * bd.Cylinder(
                radius=r_bore,
                height=faceplate_thickness + 2.0 * _ENTRY_OVERCUT,
                align=align_min,
            )
        )
        return part.cut(bore_cutter)

    dome, cavity = build_closed_center_cap(
        spec=spec,
        hub_interface=hub_interface,
        faceplate_thickness=faceplate_thickness,
        recess_bolts=recess_bolts,
        tol=tol,
    )
    return part.union(dome).cut(cavity)


def cut_faceplate_bolts(
    part: Solid,
    hub_interface: HubInterface,
    faceplate_thickness: float,
    recess_bolts: bool,
    tol: ToleranceProfile,
) -> Solid:
    """Cut the ``N`` front-entry bolt clearance or counterbored holes."""
    if recess_bolts:
        return cut_bolt_counterbore_circle(
            part,
            hub_interface,
            entry_z=faceplate_thickness,
            shaft_depth=faceplate_thickness,
            profile=tol,
        )
    return cut_bolt_clearance_circle(
        part,
        hub_interface,
        depth=faceplate_thickness,
        profile=tol,
    )
